from src.tools.guard28 import guarded
from src.tools.ultimate import ROOT


def test_guarded_release():
    code = guarded()
    assert code == (ROOT / "TAGADA_28.leek").read_text()
    assert "static real SAFETY = 0.18" in code
    assert "static boolean DEBUG_STAGES = false" in code
    assert "FEATURE_PIERCE = true" in guarded("pierce")
    assert "FEATURE_PIERCE" not in code
    assert "getMaxOperations() * 0.53" not in code
    assert "getMaxOperations() * 0.62" not in code
    assert code.count("for (integer cell in Board.order) {\n            if (Brain.spent()) break") == 3
    assert "if (stand < 0) stand = cell\n                if (Brain.spent()) break" in code
    assert code.count("if (Brain.spent()) return shots") == 3
    assert code.count("Brain.play()") == 1
