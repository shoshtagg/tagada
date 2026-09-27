# LeekScript tests

Tests are LeekScript AIs that print `debug()` lines, run in a fight against a passive dummy.

## Layout (`tagadalive/TESTS/`)

| File | Role |
|------|------|
| `mainTest` | Integration suite. Includes `includesTests`, runs on turn 1: `init()`, then the checks |
| `includesTests` | `include('../auto')` + `Settings/TestSettings` + `Service/*` |
| `Service/TestLib` | Assertion helpers |
| `Service/{Cell,Fight,Items,Map,MapDanger}Tests` | Test groups called from `mainTest` |

Includes resolve **relative to the including file's folder**, so tests reach the AI with
`include('../auto')`.

## Running

```bash
python -m src.tools.testrunner --setup   # once: creates the TagadAI_TestRunner scenario
python -m src.tools.testrunner --list
python -m src.tools.testrunner [--test <name>]
```

`testrunner` discovers remote AIs whose name contains `test` (case-insensitive) and **skips
`mainTest`**. `--setup` needs a remote `TESTS/dummyAI` as the passive opponent; that file is
not in the local tree (create it with `aisync new TESTS/dummyAI` if the account lacks it). To run `mainTest` itself, use it as the AI of a
test fight, or `localfight --ai tagadalive/TESTS/mainTest --logs`.

## Output format parsed by testrunner

```
<number> <testName> OK
<number> <testName> FAIL exp:<expected> got:<result>
```

Minimal standalone test:

```javascript
global testsDone = false
global testNumber = 0

function assertEquals(testName, expected, result) {
    testNumber += 1
    if (expected == result) debug(testNumber + ' ' + testName + ' OK')
    else debug(testNumber + ' ' + testName + ' FAIL exp:' + expected + ' got:' + result)
}

if (!testsDone) {   // globals persist across turns: run once
    assertEquals("test name", expectedValue, actualValue)
    testsDone = true
}
```

Upload a new test: `aisync new TESTS/myTest` then `aisync put TESTS/myTest tagadalive/TESTS/myTest`.
