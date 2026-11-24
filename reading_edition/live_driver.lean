import Lean
open Lean Lean.Elab

-- Each request elaborates against the same immutable, already loaded declarations.
def elaborate (text : String) (state : Command.State) : IO Frontend.State := do
  let ctx := Parser.mkInputContext text "LiveRequest.lean"
  Lean.Elab.IO.processCommands ctx {} state

def messagesJson (msgs : MessageLog) : IO Json := do
  let ms ← msgs.toList.mapM fun m => do
    return Json.mkObj [("severity", toJson (toString m.severity)), ("text", toJson (← m.data.toString))]
  return toJson ms

unsafe def main (args : List String) : IO Unit := do
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let input ← IO.FS.readFile args[0]!
  let ctx := Parser.mkInputContext input "LiveOriginal.lean"
  let (header, parserState, msgs) ← Parser.parseHeader ctx
  let opts := ({} : Options).setBool `Elab.async false
  let (env, msgs) ← processHeader header opts msgs ctx (mainModule := `LiveOriginal)
  let state ← Lean.Elab.IO.processCommands ctx parserState (Command.mkState env msgs opts)
  let stdout ← IO.getStdout
  stdout.putStrLn ((Json.mkObj [("ready", toJson (!state.commandState.messages.hasErrors)),
    ("messages", ← messagesJson state.commandState.messages)]).compress)
  stdout.flush
  let stdin ← IO.getStdin
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let result ← try
      let req ← IO.ofExcept (Json.parse line)
      let text ← IO.ofExcept (req.getObjValAs? String "command")
      let start ← IO.monoNanosNow
      let result ← elaborate text { state.commandState with messages := {}, infoState := {} }
      pure <| Json.mkObj [("ok", toJson (!result.commandState.messages.hasErrors)),
        ("elapsed_ns", toJson ((← IO.monoNanosNow) - start)),
        ("messages", ← messagesJson result.commandState.messages)]
    catch e => pure <| Json.mkObj [("ok", toJson false), ("error", toJson e.toString)]
    stdout.putStrLn result.compress
    stdout.flush
