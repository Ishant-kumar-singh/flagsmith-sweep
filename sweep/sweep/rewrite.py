"""Tree-sitter based source rewriting.

Finds feature-flag usages in JavaScript/TypeScript/Python and rewrites them
for a known verdict (ON_EVERYWHERE / OFF_EVERYWHERE). Uses tree-sitter for both
*finding* and *replacing* — never regex.

Supported patterns:
  * if/else (including negated conditions)
  * ternary / conditional expression
  * early-return guards (`if (!flag(...)) return ...;`)

Anything that does not match a supported pattern is left alone and reported in
the "needs human" list.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tree_sitter import Language, Node, Parser

from .models import Verdict

_CALLS = {
    "javascript": {"bool": {"hasFeature", "isFeatureEnabled"}, "value": {"getValue", "getFeatureValue"}},
    "typescript": {"bool": {"hasFeature", "isFeatureEnabled"}, "value": {"getValue", "getFeatureValue"}},
    "python": {"bool": {"is_feature_enabled"}, "value": {"get_feature_value"}},
}


def load_language(language: str) -> Language:
    if language in ("javascript", "typescript"):
        import tree_sitter_javascript as tsjs
        import tree_sitter_typescript as tsts

        if language == "typescript":
            return Language(tsts.language_typescript())
        return Language(tsjs.language())
    if language == "python":
        import tree_sitter_python as tspy

        return Language(tspy.language())
    raise ValueError(f"unsupported language: {language}")


@dataclass
class Edit:
    start: int
    end: int
    text: str

    def apply(self, source: str) -> str:
        return source[: self.start] + self.text + source[self.end :]


@dataclass
class RewriteResult:
    source: str
    edits: list[Edit] = field(default_factory=list)
    needs_human: list[str] = field(default_factory=list)
    transformed_count: int = 0


def _text(node: Node | None) -> str:
    return node.text.decode("utf8", "replace") if node is not None else ""


def apply_edits(source: str, edits: list[Edit]) -> str:
    """Apply edits back-to-front so byte offsets stay valid."""
    out = source
    for e in sorted(edits, key=lambda x: -x.start):
        out = e.apply(out)
    return out


def _is_simple_statement(node: Node | None) -> bool:
    if node is None:
        return False
    if node.type in ("statement_block", "block"):
        return len(node.named_children) == 1
    return True


class SweepRewriter:
    def __init__(self, language: str, call_names: set[str] | None = None):
        self.language = language
        self.parser = Parser(load_language(language))
        names = _CALLS.get(language, {"bool": set(), "value": set()})
        self.bool_calls = call_names or names["bool"]
        self.value_calls = names["value"]

    # ---- detection -------------------------------------------------------
    def call_target(self, node: Node) -> str | None:
        """Return the callable name if `node` is a call to <object>.<name>('flag')."""
        fn = node.child_by_field_name("function")
        if fn is None:
            return None
        if fn.type in ("member_expression", "attribute"):
            prop = fn.child_by_field_name("property") or fn.child_by_field_name("attribute")
            return _text(prop).strip() if prop else None
        return _text(fn).strip()

    def call_flag_name(self, node: Node) -> str | None:
        args = node.child_by_field_name("arguments")
        if args is None:
            return None
        for child in args.named_children:
            if child.type in ("string", "concatenated_string"):
                return _text(child).strip("'\"")
        return None

    def is_flag_call(self, node: Node, flag_name: str) -> bool:
        if node.type not in ("call_expression", "call"):
            return False
        target = self.call_target(node)
        return target in self.bool_calls and self.call_flag_name(node) == flag_name

    def is_value_call(self, node: Node, flag_name: str) -> bool:
        if node.type not in ("call_expression", "call"):
            return False
        return self.call_target(node) in self.value_calls and self.call_flag_name(node) == flag_name

    @staticmethod
    def _unwrap_parentheses(node: Node) -> Node:
        while node.type in ("parenthesized_expression",) and node.named_children:
            node = node.named_children[0]
        return node

    def condition_info(self, node: Node, flag_name: str) -> tuple[bool, Node] | None:
        """If `node` is (a negation of) a flag call, return (negated, call_node)."""
        node = self._unwrap_parentheses(node)
        if self.is_flag_call(node, flag_name):
            return False, node
        # unary negation: JS '!', Python 'not'
        if node.type in ("unary_expression", "not_operator", "boolean_operator"):
            child = node.child_by_field_name("argument")
            if child is None and node.named_children:
                child = node.named_children[0]
            if child is not None and self.is_flag_call(child, flag_name):
                return True, child
        return None

    def _contains_flag_call(self, node: Node, flag_name: str) -> bool:
        if self.is_flag_call(node, flag_name):
            return True
        for child in node.named_children:
            if self._contains_flag_call(child, flag_name):
                return True
        return False

    # ---- rewrite ---------------------------------------------------------
    MAX_DEPTH = 5

    def _resolve_branch(self, text: str, flag_name: str, verdict: Verdict, depth: int) -> str:
        """Rewrite nested usages inside a kept branch text."""
        if depth >= self.MAX_DEPTH:
            return text
        inner = self._rewrite(text, flag_name, verdict, depth + 1)
        if inner.edits:
            return apply_edits(text, inner.edits)
        return text

    def _rewrite(self, source: str, flag_name: str, verdict: Verdict, depth: int = 0) -> RewriteResult:
        tree = self.parser.parse(bytes(source, "utf8"))
        edits: list[Edit] = []
        needs_human: list[str] = []
        seen: set[int] = set()
        transformed = 0

        def visit(node: Node) -> None:
            nonlocal transformed

            def bump() -> None:
                nonlocal transformed
                transformed += 1

            if node.type == "if_statement" and id(node) not in seen:
                self._handle_if(node, source, flag_name, verdict, edits, needs_human, seen, bump, depth)
            elif node.type in ("conditional_expression", "ternary_expression") and id(node) not in seen:
                self._handle_ternary(node, source, flag_name, verdict, edits, needs_human, seen, bump, depth)
            for child in node.children:
                visit(child)

        visit(tree.root_node)
        edits.sort(key=lambda e: e.start)
        return RewriteResult(source=source, edits=edits, needs_human=needs_human, transformed_count=transformed)

    def rewrite_condition_branch(self, source: str, flag_name: str, verdict: Verdict) -> RewriteResult:
        return self._rewrite(source, flag_name, verdict, 0)

    @staticmethod
    def _branch_body(node: Node | None) -> Node | None:
        """Extract the substantive body of a consequence/alternative node."""
        if node is None:
            return None
        if node.type == "else_clause":
            kids = node.named_children
            return kids[0] if kids else None
        return node

    def _final_replacement(self, branch_node: Node | None, resolved: str, indent_col: int) -> str:
        """If the kept branch is a single-statement block, strip the braces and
        drop the block's extra indentation so the statement inherits the
        surrounding line's indentation."""
        if branch_node is not None and branch_node.type in ("statement_block", "block"):
            kids = branch_node.named_children
            if len(kids) == 1 and kids[0].type not in ("statement_block", "block"):
                t = resolved.strip()
                if t.startswith("{") and t.endswith("}"):
                    inner = t[1:-1].strip()
                    lines = [ln.strip() for ln in inner.splitlines() if ln.strip()]
                    return "\n".join(lines)
        return resolved

    def _handle_if(
        self, node: Node, source: str, flag_name: str, verdict: Verdict,
        edits: list[Edit], needs_human: list[str], seen: set[int], bump, depth: int,
    ) -> None:
        cond = node.child_by_field_name("condition")
        if cond is None:
            return
        info = self.condition_info(cond, flag_name)
        if info is None:
            if self._contains_flag_call(cond, flag_name):
                needs_human.append(f"line {node.start_point.row+1}: unsupported condition pattern")
            return
        negated, _call = info
        consequence = self._branch_body(node.child_by_field_name("consequence"))
        alternative = node.child_by_field_name("alternative")
        alt_body = self._branch_body(alternative)

        # early-return guard (only when there is no else clause)
        if alternative is None and self._is_early_return(consequence):
            self._handle_early_return(node, source, verdict, negated, edits, needs_human, seen, bump)
            return

        # if/else
        if alternative is None:
            # no else: a single-sided guard. Keep consequence if the branch is live.
            keep = None
            if verdict is Verdict.ON_EVERYWHERE and not negated:
                keep = consequence
            elif verdict is Verdict.OFF_EVERYWHERE and negated:
                keep = consequence
            if keep is not None:
                repl = self._resolve_branch(_text(keep), flag_name, verdict, depth)
                edits.append(Edit(node.start_byte, node.end_byte, self._final_replacement(keep, repl, node.start_point.column)))
                seen.add(id(node)); bump()
            return

        # full if/else
        if alt_body is not None and alt_body.type == "if_statement":
            needs_human.append(f"line {node.start_point.row+1}: else-if chain not supported")
            return

        if verdict is Verdict.ON_EVERYWHERE:
            keep = consequence if not negated else alt_body
        else:
            keep = alt_body if not negated else consequence
        if keep is not None:
            repl = self._resolve_branch(_text(keep), flag_name, verdict, depth)
            edits.append(Edit(node.start_byte, node.end_byte, self._final_replacement(keep, repl, node.start_point.column)))
            seen.add(id(node))
            bump()

    def _handle_ternary(
        self, node: Node, source: str, flag_name: str, verdict: Verdict,
        edits: list[Edit], needs_human: list[str], seen: set[int], bump, depth: int,
    ) -> None:
        cond = node.child_by_field_name("condition")
        info = self.condition_info(cond, flag_name)
        if info is None:
            if self._contains_flag_call(cond, flag_name):
                needs_human.append(f"line {node.start_point.row+1}: unsupported ternary condition")
            return
        negated, _ = info
        consequence = node.child_by_field_name("consequence")
        alternative = node.child_by_field_name("alternative")
        if consequence is None or alternative is None:
            return
        pick = consequence if negated else alternative
        if verdict is Verdict.ON_EVERYWHERE:
            pick = alternative if negated else consequence
        repl = self._resolve_branch(_text(pick), flag_name, verdict, depth)
        edits.append(Edit(node.start_byte, node.end_byte, repl))
        seen.add(id(node))
        bump()

    def _is_early_return(self, node: Node | None) -> bool:
        if node is None:
            return False
        if node.type == "return_statement":
            return True
        if node.type in ("statement_block", "block"):
            return len(node.named_children) == 1 and node.named_children[0].type == "return_statement"
        return False

    def _handle_early_return(
        self, node: Node, source: str, verdict: Verdict, negated: bool,
        edits: list[Edit], needs_human: list[str], seen: set[int], bump,
    ) -> None:
        consequence = self._branch_body(node.child_by_field_name("consequence"))
        ret = consequence
        # guard style: `if (!flag) return ...;`
        if negated:
            if verdict is Verdict.ON_EVERYWHERE:
                # guard never fires -> drop the whole if
                edits.append(Edit(node.start_byte, node.end_byte, ""))
                seen.add(id(node)); bump()
            else:
                # guard always fires -> keep just the return
                edits.append(Edit(node.start_byte, node.end_byte, _text(ret)))
                seen.add(id(node)); bump()
        else:
            # `if (flag) return ...;`  -> flag ON means always return
            if verdict is Verdict.ON_EVERYWHERE:
                edits.append(Edit(node.start_byte, node.end_byte, _text(ret)))
                seen.add(id(node)); bump()
            # OFF: drop the statement entirely
            elif verdict is Verdict.OFF_EVERYWHERE:
                edits.append(Edit(node.start_byte, node.end_byte, ""))
                seen.add(id(node)); bump()


def rewrite_source(
    source: str, language: str, flag_name: str, verdict: Verdict,
    call_names: set[str] | None = None,
) -> RewriteResult:
    rw = SweepRewriter(language, call_names)
    return rw.rewrite_condition_branch(source, flag_name, verdict)
