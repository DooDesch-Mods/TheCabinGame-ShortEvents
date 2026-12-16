"""
In-game check: the red balloons event uses the reduced goal and ends with the gold balloon.

    python mods/CabinShortEvents/repository/tests/ingame_balloon.py [--mods ShortEvents|all] [--src ShortEvents=<dir>]

Solo, seated, own turn: the original EC_RedBalloons card is spawned through the scripted scene
(Workspace/tools/nexus/short-event-scene.lua), ejected and started with the original Blueprint events.
Red balloons are popped through their original Interact until the reduced goal is reached, then the gold
balloon. No natural card draw and no physical aim are claimed.
"""
import argparse
import sys
import time
from pathlib import Path

# The workspace root holds Workspace/tools/cabin; found by walking up so worktree checkouts work too.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "Workspace/tools/cabin/check.py").exists())
sys.path.insert(0, str(ROOT / "Workspace/tools/cabin"))
from check import Run  # noqa: E402

SCENE = (ROOT / "Workspace/tools/nexus/short-event-scene.lua").as_posix()

# The scene asserts Board.GameStarted, which the game sets only after the first full turn. An event card
# can come up in the first turn, so the check drops that one guard; GameMode.GameStarted is still required.
CALL = """
local M=rawget(_G,"CABIN_CHECK_SCENE")
if not M then
  local f=assert(io.open(%r,"r")); local src=f:read("a"); f:close()
  local patched,n=src:gsub('bool%%(c%%.board%%.GameStarted,"Board%%.GameStarted"%%) and ','')
  assert(n==1,"scene GameStarted guard not found")
  M=assert(load(patched,"short-event-scene"))()
end
rawset(_G,"CABIN_CHECK_SCENE",M)
local c=cabin.ctx()
local ok,result=pcall(M.run,%r,{world=c.world,pc=c.pc,directory="cabin-check"})
if not ok then return {ok=false,error=tostring(result)} end
local task=result.task or {}
local card=result.card_state or {}
local event=result.observed and result.observed.event_active
local reds,golds,gold_popped=0,0,false
for _,b in ipairs((result.event_actors or {}).RedBalloon_BP_C or {}) do reds=reds+1 end
for _,b in ipairs((result.event_actors or {}).GoldBalloon_BP_C or {}) do golds=golds+1; gold_popped=gold_popped or b.popped end
local kind=result.interaction and result.interaction.kind
return {ok=true,status=result.status,goal=task.returned_goal,original=task.original_goal,expected=task.expected_default_goal,
  popped=task.balloons_popped,card_status=card.status,transition=card.in_transition,ejecting=card.eject_timeline_playing,
  event=event,reds=reds,golds=golds,gold_popped=gold_popped,kind=kind}
"""


TURN = """
local b=FindFirstOf("GameBoard_BP_C"); local p=cabin.ctx().pc.Pawn
local mode=StaticFindObject("/Script/Engine.Default__GameplayStatics"):GetGameMode(cabin.ctx().world)
return {current=b.CurrentPlayerTurn:IsValid() and b.CurrentPlayerTurn:GetAddress()==p:GetAddress() and p.IsCurrentTurn
  and p.FinishSittingCanStartTurn and not p.Chair.SitTransitioning and not p.TTurnTransition,
  in_turn=p.IsInTurn, mode_started=mode.GameStarted}
"""


def scene(run, op):
    return run.g.lua(CALL % (SCENE, op), timeout=20)


def until(fn, ok, timeout, step=0.3):
    end = time.time() + timeout
    value = fn()
    while not ok(value) and time.time() < end:
        time.sleep(step)
        value = fn()
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mods", default="ShortEvents")
    parser.add_argument("--src", action="append")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    run = Run.up(mods=args.mods, go="seated", src=args.src)
    run.begin("balloon event (%s)" % args.mods)
    # Seated ends while the chair transition runs; the board assigns the first turn a few seconds later.
    turn = lambda: run.g.lua(TURN)  # noqa: E731
    mine = until(turn, lambda s: s.get("current"), 30)
    run.check("board gave the first turn to the local player", mine.get("current") is True, mine)
    run.g.op("table_begin_turn")
    begun = until(turn, lambda s: s.get("in_turn"), 30)
    run.check("own turn begun", begun.get("in_turn") is True, begun)

    prepared = scene(run, "short_scene_balloon_prepare")
    run.check("original balloon card spawned", prepared.get("ok") and prepared.get("card_status") == 2, prepared)
    ejected = scene(run, "short_scene_balloon_eject")
    run.check("original eject started", ejected.get("ok"), ejected)
    ready = until(lambda: scene(run, "short_scene_balloon_read"),
                  lambda s: s.get("ok") and s.get("card_status") == 0 and not s.get("transition") and not s.get("ejecting"), 20)
    run.check("eject finished", ready.get("card_status") == 0 and not ready.get("ejecting"), ready)
    started = scene(run, "short_scene_balloon_start")
    run.check("event started", started.get("ok") and started.get("event") is True, started)
    goal, original, expected = started.get("goal"), started.get("original"), started.get("expected")
    run.check("goal reduced to the default two thirds", goal == expected and goal is not None and goal < original,
              "goal=%s original=%s expected=%s" % (goal, original, expected))

    pops, last = 0, started
    deadline = time.time() + 120
    while time.time() < deadline and not last.get("gold_popped"):
        answer = scene(run, "short_scene_balloon_pop_one")
        if answer.get("ok"):
            pops += 1
            last = answer
        elif "no unpopped RedBalloon" in answer.get("error", "") or "no actual unpopped" in answer.get("error", ""):
            time.sleep(0.5)
        else:
            last = answer
            break
    run.check("red balloons popped up to the reduced goal", (last.get("popped") or 0) >= (goal or 1) and pops > (goal or 0),
              "popped=%s goal=%s interactions=%s" % (last.get("popped"), goal, pops))
    run.check("gold balloon popped", last.get("gold_popped") is True or last.get("kind") == "gold", last)
    run.check("card left the active state after the gold balloon", last.get("card_status") not in (0, 2, None), last)
    # The scene's cleanup step calls the original End_E. The game closes the event later in its own card
    # flow, which ShortEvents does not touch, so only the dispatch is checked here.
    ended = scene(run, "short_scene_balloon_cleanup")
    run.check("original End_E dispatched after the win", ended.get("status") == "original_end_pending", ended)
    line = run.wait_line(0, r"\[CabinShortEvents\] info: event goal actor=.*EC_RedBalloons", 1)
    run.check("ShortEvents goal hook logged", line is not None, (line or "")[-160:])
    run.check("no Lua errors", not run.g.errors(), run.g.errors()[:3])
    return run.finish(keep=args.keep)


if __name__ == "__main__":
    sys.exit(main())
