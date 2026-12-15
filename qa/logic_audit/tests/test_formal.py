"""The verifiers must be right before they are allowed to grade anything.

Every test here either checks a textbook-known result or feeds the verifier a *plausible-looking
wrong answer* and requires it to be rejected.
"""
import pytest

from aura_logic.formal import constraints as C
from aura_logic.formal import fol
from aura_logic.formal import propositional as P
from aura_logic.formal import planning as PL
from aura_logic.formal import rules as R


# -- propositional -------------------------------------------------------------------------------
def test_modus_ponens_and_tollens_are_valid_and_their_fallacies_are_not():
    p, q = P.parse("p"), P.parse("q")
    imp = P.parse("p -> q")
    assert P.entails([imp, p], q)                                    # modus ponens
    assert P.entails([imp, P.parse("~q")], P.parse("~p"))            # modus tollens
    assert not P.entails([imp, q], p)                                # affirming the consequent
    assert not P.entails([imp, P.parse("~p")], P.parse("~q"))        # denying the antecedent


def test_double_negation_and_de_morgan_equivalences():
    assert P.equivalent(P.parse("~~p"), P.parse("p"))
    assert P.equivalent(P.parse("~(p & q)"), P.parse("~p | ~q"))
    assert not P.equivalent(P.parse("~(p & q)"), P.parse("~p & ~q"))
    assert P.equivalent(P.parse("p -> q"), P.parse("~q -> ~p"))      # contraposition
    assert not P.equivalent(P.parse("p -> q"), P.parse("q -> p"))    # converse


def test_precedence_and_right_associative_implication():
    assert P.equivalent(P.parse("p -> q -> r"), P.parse("p -> (q -> r)"))
    assert not P.equivalent(P.parse("p -> q -> r"), P.parse("(p -> q) -> r"))
    assert P.equivalent(P.parse("p | q & r"), P.parse("p | (q & r)"))


def test_three_way_labels_and_witnesses():
    prem = [P.parse("a -> b"), P.parse("b -> c"), P.parse("a")]
    assert P.three_way(prem, P.parse("c")).label == "True"
    assert P.three_way(prem, P.parse("~c")).label == "False"
    v = P.three_way([P.parse("a -> b")], P.parse("b"))
    assert v.label == "Unknown" and v.model_for_conclusion and v.model_for_negation
    assert P.three_way([P.parse("a"), P.parse("~a")], P.parse("b")).label == "Inconsistent"


def test_countermodel_is_accepted_only_if_it_really_is_one():
    prem, concl = [P.parse("a -> b"), P.parse("b")], P.parse("a")
    assert P.check_countermodel(prem, concl, {"a": False, "b": True})[0]
    ok, why = P.check_countermodel(prem, concl, {"a": True, "b": True})
    assert not ok and "conclusion is true" in why
    ok, why = P.check_countermodel(prem, concl, {"a": False, "b": False})
    assert not ok and "premise 2" in why
    assert not P.check_countermodel(prem, concl, {"a": False})[0]


def test_parse_errors_are_loud():
    for bad in ["p &", "(p", "p q", "-> p", "p $ q"]:
        with pytest.raises(P.ParseError):
            P.parse(bad)


def test_both_engines_agree_on_random_formulas():
    import random
    rng = random.Random(7)
    names = list("pqrs")

    def gen(d):
        if d == 0 or rng.random() < 0.2:
            return rng.choice(names)
        op = rng.choice(["&", "|", "->", "<->", "^"])
        return f"({gen(d - 1)} {op} {gen(d - 1)})" if rng.random() < .85 else f"~{gen(d - 1)}"

    for _ in range(150):
        P.satisfiable(P.parse(gen(4)), P.parse(gen(3)))        # raises if the engines disagree


# -- first-order ---------------------------------------------------------------------------------
def test_syllogisms_and_the_existential_trap():
    prem = ["forall x. (Man(x) -> Mortal(x))", "Man(socrates)"]
    assert fol.three_way(prem, "Mortal(socrates)").label == "True"
    # all A are B, some B are C  does NOT give  some A are C
    prem2 = ["forall x. (A(x) -> B(x))", "exists x. (B(x) & C(x))"]
    assert fol.three_way(prem2, "exists x. (A(x) & C(x))").label == "Uncertain"


def test_quantifier_order_matters():
    ea = "forall x. exists y. Loves(x, y)"
    ae = "exists y. forall x. Loves(x, y)"
    assert fol.entails([ae], ea) is True
    assert fol.entails([ea], ae) is False


def test_fol_inconsistent_premises_are_flagged_not_graded():
    assert fol.three_way(["P(a)", "~P(a)"], "Q(a)").label == "Inconsistent"


def test_fol_arity_clash_is_an_error():
    with pytest.raises(fol.FolParseError):
        fol.compile_formulas(["P(a)", "P(a, b)"])


# -- rules and proofs ------------------------------------------------------------------------------
def _theory(sem="cwa"):
    facts = {"f1": (("bob", "big"), True), "f2": (("bob", "green"), True), "f3": (("dan", "big"), False)}
    rules = {
        "r1": R.Rule("r1", ((("?x", "big"), True), (("?x", "green"), True)), (("?x", "red"), True)),
        "r2": R.Rule("r2", ((("?x", "red"), True),), (("?x", "round"), True)),
    }
    return R.Theory(facts, rules, sem)


def test_multihop_depth_and_world_assumptions():
    t = _theory("cwa")
    assert R.answer(t, ("bob", "round")) == ("True", 2)
    assert R.answer(t, ("dan", "round")) == ("False", None)                # NAF
    assert R.answer(_theory("owa"), ("dan", "round")) == ("Unknown", None)  # open world


def test_proof_certificate_valid_and_invalid():
    t = _theory()
    good = [R.ProofStep(1, (("bob", "red"), True), ("f1", "f2", "r1")),
            R.ProofStep(2, (("bob", "round"), True), ("s1", "r2"))]
    assert R.validate_proof(t, good, (("bob", "round"), True))[0]
    # right conclusion, bogus justification: cites a rule that does not apply
    bogus = [R.ProofStep(1, (("bob", "round"), True), ("f1", "r2"))]
    ok, why = R.validate_proof(t, bogus, (("bob", "round"), True))
    assert not ok and "step 1" in why
    # skipping the intermediate step
    skip = [R.ProofStep(1, (("bob", "round"), True), ("f1", "f2", "r1", "r2"))]
    assert not R.validate_proof(t, skip, (("bob", "round"), True))[0]
    # a proof of the wrong thing
    assert not R.validate_proof(t, good[:1], (("bob", "round"), True))[0]


# -- planning --------------------------------------------------------------------------------------
def blocks():
    a = lambda *x: tuple(x)  # noqa: E731
    schemas = (
        PL.Schema("pick-up", ("?x",), pre_pos=(a("clear", "?x"), a("ontable", "?x"), a("handempty")),
                  add=(a("holding", "?x"),), delete=(a("clear", "?x"), a("ontable", "?x"), a("handempty"))),
        PL.Schema("put-down", ("?x",), pre_pos=(a("holding", "?x"),),
                  add=(a("clear", "?x"), a("ontable", "?x"), a("handempty")), delete=(a("holding", "?x"),)),
        PL.Schema("stack", ("?x", "?y"), pre_pos=(a("holding", "?x"), a("clear", "?y")),
                  add=(a("on", "?x", "?y"), a("clear", "?x"), a("handempty")),
                  delete=(a("holding", "?x"), a("clear", "?y"))),
        PL.Schema("unstack", ("?x", "?y"), pre_pos=(a("on", "?x", "?y"), a("clear", "?x"), a("handempty")),
                  add=(a("holding", "?x"), a("clear", "?y")),
                  delete=(a("on", "?x", "?y"), a("clear", "?x"), a("handempty"))),
    )
    return PL.Domain(schemas, (("a", "b"), ("b", "b"), ("c", "b")))


INIT = [("ontable", "a"), ("on", "b", "a"), ("on", "c", "b"), ("clear", "c"), ("handempty",)]  # a,b,c tower
GOAL = PL.Goal(pos=(("on", "a", "b"), ("on", "b", "c")))


def test_solver_finds_shortest_plan_and_validator_accepts_it():
    status, plan = PL.solve(blocks(), INIT, GOAL)
    assert status == "solved"
    rep = PL.validate_plan(blocks(), INIT, plan, GOAL)
    assert rep.valid and rep.goal_met and rep.steps_executed == len(plan)
    assert len(plan) > 0                      # the goal does not already hold in the initial state


def test_plausible_but_inexecutable_plan_is_rejected():
    plan = [("unstack", ("b", "a")), ("stack", ("b", "c")), ("pick-up", ("a",)), ("stack", ("a", "b"))]
    rep = PL.validate_plan(blocks(), INIT, plan, GOAL)
    assert not rep.valid and rep.failure == "precondition" and rep.failed_step == 1   # b is not clear


def test_executable_plan_that_misses_the_goal_is_rejected():
    plan = [("unstack", ("c", "b")), ("put-down", ("c",))]
    rep = PL.validate_plan(blocks(), INIT, plan, GOAL)
    assert rep.failure == "goal" and not rep.goal_met and rep.steps_executed == 2


def test_hallucinated_action_or_object_is_rejected():
    assert PL.validate_plan(blocks(), INIT, [("teleport", ("a",))], GOAL).failure == "unknown_action"
    assert PL.validate_plan(blocks(), INIT, [("pick-up", ("zzz",))], GOAL).failure == "bad_arguments"


def test_invariant_and_mandatory_state_enforcement():
    status, plan = PL.solve(blocks(), INIT, GOAL)
    inv = [PL.Invariant("never", (("holding", "c"),))]
    rep = PL.validate_plan(blocks(), INIT, plan, GOAL, invariants=inv)
    assert not rep.valid and rep.invariant_violations
    rep = PL.validate_plan(blocks(), INIT, plan, GOAL, mandatory=[("on", "c", "a")])
    assert rep.mandatory_missing == ["on c a"] and not rep.valid


def test_unreachable_goal_is_reported_unreachable_by_two_independent_engines():
    # Goal needs a to be on itself's tower in an impossible configuration: on(a,b) and on(b,a).
    goal = PL.Goal(pos=(("on", "a", "b"), ("on", "b", "a")))
    assert PL.solve(blocks(), INIT, goal)[0] == "unreachable"
    assert PL.z3_reachable(blocks(), INIT, goal, horizon=6) is False


def test_z3_and_bfs_agree_on_reachability_and_length():
    status, plan = PL.solve(blocks(), INIT, GOAL)
    n = len(plan)
    assert PL.z3_reachable(blocks(), INIT, GOAL, horizon=n) is True
    assert PL.z3_reachable(blocks(), INIT, GOAL, horizon=n - 1) is False        # BFS plan is optimal


def test_plan_text_parsing_is_strict():
    d = blocks()
    assert PL.parse_plan_text("PLAN:\n1. unstack c b\n(put-down c)\nstack(b, c)\nEND", d) == [
        ("unstack", ("c", "b")), ("put-down", ("c",)), ("stack", ("b", "c"))]
    with pytest.raises(ValueError):
        PL.parse_plan_text("PLAN:\nunstack c b\nthen do something clever\nEND", d)


def test_domain_roundtrip():
    d = blocks()
    assert PL.domain_from_dict(PL.domain_to_dict(d)) == d


# -- constraints ------------------------------------------------------------------------------------
def test_numeric_assignment_checked_not_trusted():
    spec = {"vars": {"x": [0, 50], "y": [0, 50]}, "constraints": ["x + y == 10", "x > 2*y"]}
    assert C.status(spec)[0] == "sat"
    assert C.check_assignment(spec, {"x": 7, "y": 3})[0]
    ok, bad = C.check_assignment(spec, {"x": 5, "y": 5})
    assert not ok and bad


def test_entailment_uniqueness_and_unsat():
    spec = {"vars": {"x": [0, 9], "y": [0, 9]}, "constraints": ["x + y == 9", "x - y == 1"]}
    assert C.unique_solution(spec, "x") == (True, 5)
    assert C.three_way(spec, "x == 5") == "True"
    assert C.three_way(spec, "x == 4") == "False"
    loose = {"vars": {"x": [0, 9]}, "constraints": ["x > 2"]}
    assert C.three_way(loose, "x == 5") == "Unknown"
    assert C.status({"vars": {"x": [0, 9]}, "constraints": ["x > 5", "x < 3"]})[0] == "unsat"


def test_temporal_reasoning_transitivity_and_contradiction():
    spec = {"events": ["a", "b", "c"], "temporal": ["before(a, b)", "before(b, c)"]}
    assert C.three_way(spec, "before(a, c)") == "True"
    assert C.three_way(spec, "after(a, c)") == "False"
    spec2 = {"events": ["a", "b"], "temporal": ["during(a, b)"]}
    assert C.three_way(spec2, "before(a, b)") == "False"
    assert C.status({"events": ["a", "b"], "temporal": ["before(a, b)", "before(b, a)"]})[0] == "unsat"


def test_expression_whitelist_refuses_code():
    with pytest.raises(C.ConstraintError):
        C.compile_spec({"vars": {"x": [0, 1]}, "constraints": ["__import__('os').system('true')"]})
