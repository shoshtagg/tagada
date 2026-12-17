"""Export an isolated, budgeted release without changing the historical champion."""
from src.tools.spacing import build


def guarded(mode="select"):
    code = build(mode)

    def edit(anchor, replacement, expected=1):
        nonlocal code
        if code.count(anchor) != expected:
            raise ValueError(anchor)
        code = code.replace(anchor, replacement)

    edit("static real SAFETY = 0.70", """// Budget de recherche : 18 %, réserve de 10 points avant la limite de 28 %.
    static real SAFETY = 0.18
    static boolean FEATURE_SHARED_WALK = true
    static boolean DEBUG_STAGES = false
    static boolean spent() {
        return getOperations() >= getMaxOperations() * Brain.SAFETY
    }""")
    for rate in ("0.53", "0.62"):
        edit("getOperations() > getMaxOperations() * " + rate, "Brain.spent()")
    for anchor, stop, count in [
        ("for (Spec spec in Kit.all) {", "return shots", 1),
        ("for (integer at in Plan.aims(spec)) {", "return shots", 1),
        ("for (integer spot in Plan.nearby(spec.minRange)) {", "return shots", 1),
        ("for (integer cell in Board.order) {", "break", 3),
        ("while (count(frontier) > 0) {", "return;", 1),
        ("for (integer c = 0; c < Board.CELLS; c++) {", "return;", 1),
    ]:
        edit(anchor, anchor + "\n            if (Brain.spent()) " + stop, count)
    edit("if (!armed) {", "if (Brain.spent()) return;\n        if (!armed) {")
    edit("if (target < 0) {", "if (Brain.spent()) return;\n        if (target < 0) {")
    edit("if (stand < 0) return false", "if (stand < 0 || Brain.spent()) return false")
    edit("if (Plan.fire(pick)) {", """boolean success = Plan.fire(pick)
                // Même un échec peut avoir coûté un déplacement ou un changement d'arme.
                if (!success && ((getCell() ?? -1) != State.cell || (getTP() ?? 0) != State.tp)) {
                    acted = true
                    break
                }
                if (success) {""")
    walk = "Board.walk(State.cell, State.mp, State.blocked)"
    edit(walk + "\n\n\t\tinteger stand", "if (!Brain.FEATURE_SHARED_WALK) " + walk + "\n\n\t\tinteger stand")
    edit("boolean acted = false", """if (Brain.spent()) return;
            // Une seule exploration par série de tirs depuis la même case.
            if (Brain.FEATURE_SHARED_WALK) Board.walk(State.cell, State.mp, State.blocked)
            if (Brain.DEBUG_STAGES) debug('plan ' + getOperations())
            boolean acted = false""")
    edit("if (getOperations() > ceiling) break", "if (getOperations() >= ceiling) return;")
    edit("if (getOperations() >= ceiling) break", "if (getOperations() >= ceiling) return;")
    edit("if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON", "if (Brain.spent()) return;\n            if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON")
    edit("State.refresh()", "if (Brain.spent()) return;\n        State.refresh()", 2)
    edit("Field.survey()", "if (Brain.spent()) return;\n        Field.survey()", 2)
    edit("Array<Shot> shots = Plan.generate()", """if (Brain.spent()) return;
            if (Brain.DEBUG_STAGES) debug('survey ' + getOperations())
            Array<Shot> shots = Plan.generate()""")
    return code


if __name__ == "__main__":
    print(guarded(), end="")
