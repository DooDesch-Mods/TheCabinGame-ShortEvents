"""
In-game check: the ShortEvents overlay classes load on the installed game build and keep the game's own
components, so the overlay does not roll back a game update.

    python mods/CabinShortEvents/repository/tests/ingame_overlay_load.py

EC_RedBalloons references Cellar_BP's PumpkinBall component since game build 26649725; an overlay cloned
from an older build lacks that reference. Cellar_BP is loaded at the menu anyway, so the reference is read
from the committed container instead of the running game. Game build 27421279 added the disconnect events
listed in BUILD_FUNCTIONS; the overlay class must carry them as well.
"""
import argparse
import sys
from pathlib import Path

# The workspace root holds Workspace/tools/cabin; found by walking up so worktree checkouts work too.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "Workspace/tools/cabin/check.py").exists())
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Workspace/tools/cabin"))
from check import Run  # noqa: E402

CLASSES = {
    "balloons": "/Game/CabinGameContent/BoardGameStuff/Cards/EventCards/EC_RedBalloons.EC_RedBalloons_C",
    "train": "/Game/Cursed_Doll/AI_Stuff/ToyTrain/AIPawn_ToyTrain.AIPawn_ToyTrain_C",
}

# EC_RedBalloons functions that game build 27421279 added.
BUILD_FUNCTIONS = ["PlayerDisconnected_E", "PlayerQuit_ED_Event", "UnbindDisconnect_E"]

def lua_list(names):
    return "{" + ",".join('"%s"' % n for n in names) + "}"


LOAD = """
local path=%r
local cls=StaticFindObject(path)
if not cls or not cls:IsValid() then
  local k=StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
  cls=k:LoadClassAsset_Blocking(k:Conv_SoftClassPathToSoftClassRef(k:MakeSoftClassPath(path)))
end
if not cls or not cls:IsValid() then return {loaded=false} end
local goal=StaticFindObject(path .. ":CabinShortEventGoal")
return {loaded=true, goal=goal~=nil and goal:IsValid()}
"""


def pumpkin_reference():
    # The container is written uncompressed, so the name map of EC_RedBalloons is readable in the .ucas.
    data = (REPO / "Paks/CabinShortEvents_P.ucas").read_bytes()
    return b"PumpkinBall_GEN_VARIABLE" in data and b"Cellar_BP" in data, "CabinShortEvents_P.ucas name map"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", action="append")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    ok, detail = pumpkin_reference()
    run = Run.up(mods="ShortEvents", go="menu", src=args.src)
    run.begin("overlay load")
    run.check("container: balloons keep Cellar_BP PumpkinBall reference", ok, detail)
    for name, path in CLASSES.items():
        state = run.g.lua(LOAD % path)
        run.check("%s: class loads" % name, state.get("loaded") is True, state)
        run.check("%s: CabinShortEventGoal present" % name, state.get("goal") is True, state)
    build = run.g.lua("local o={} for _,n in ipairs(%s) do local f=StaticFindObject(%r..':'..n) o[n]=f~=nil and f:IsValid() end return o"
                      % (lua_list(BUILD_FUNCTIONS), CLASSES["balloons"]))
    run.check("balloons: build 27421279 disconnect events present", isinstance(build, dict) and all(build.values()) and len(build) == 3, build)
    run.check("game still answers", run.g.lua("return 1") == 1)
    run.check("no Lua errors", not run.g.errors(), run.g.errors()[:3])
    return run.finish(keep=args.keep)


if __name__ == "__main__":
    sys.exit(main())
