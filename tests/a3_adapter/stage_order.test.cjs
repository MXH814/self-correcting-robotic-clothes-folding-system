const test = require("node:test")
const assert = require("node:assert/strict")
const {checkStageOrder} = require("./live_browser.cjs")

const left = {task:"a", state:"RUNNING", stage:"LEFT"}
const right = {...left, stage:"RIGHT"}
const finish = {...left, stage:"FINISH"}

test("regrasp and duplicate updates can repeat the current stage", ()=>{
  const recovery = {...left, state:"RECOVERING"}
  checkStageOrder([left, recovery, left, right, right, finish, finish], "a", "B")
})

test("a completed running stage cannot recur later", ()=>{
  for (const phases of [[left, right, left, finish], [left, right, finish, right]]) {
    assert.throws(()=>checkStageOrder(phases, "a", "A"), /UI_STAGE_ORDER/)
  }
})

test("missing signal can skip motion but must still belong to this task", ()=>{
  const waiting = {...left, state:"WAITING_ASSISTANCE"}
  checkStageOrder([waiting], "a", "C")
  assert.throws(()=>checkStageOrder([], "a", "C"), /UI_STAGE_ORDER/)
  assert.throws(()=>checkStageOrder([waiting], "b", "C"), /UI_STAGE_ORDER/)
})
