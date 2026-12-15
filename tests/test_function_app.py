import importlib.util
import sys
from pathlib import Path

APP_FILE = Path(__file__).parents[1] / "function_app" / "function_app.py"


def test_function_app_registers_four_timers() -> None:
    spec = importlib.util.spec_from_file_location("function_app", APP_FILE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["function_app"] = module
    spec.loader.exec_module(module)

    functions = {f.get_function_name(): f for f in module.app.get_functions()}
    assert set(functions) == {"land_openboards", "land_dwd", "land_stations", "land_history"}
    triggers = {n: f.get_trigger().schedule for n, f in functions.items()}
    assert triggers["land_openboards"] == "0 */2 * * * *"
