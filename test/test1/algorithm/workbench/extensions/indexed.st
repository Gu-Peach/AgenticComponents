(* One workpiece on the indexed fixture. Request remains asserted until the matching verified completion. *)
FUNCTION_BLOCK WeldingCell
VAR_INPUT Confirmed : DINT; Halt : BOOL; OmitProcess : BOOL; END_VAR
VAR_OUTPUT Request : DINT := 1; Complete : BOOL; END_VAR
IF Halt THEN
    Request := 0;
ELSIF Request > 0 AND Confirmed = Request THEN
    CASE Request OF
        1: Request := 2;
        2: IF OmitProcess THEN Request := 4; ELSE Request := 3; END_IF;
        3: Request := 4;
        4: Request := 5;
        5: Request := 0; Complete := TRUE;
    END_CASE;
END_IF;
END_FUNCTION_BLOCK

PROGRAM Main
VAR_INPUT LastDone : DINT; HaltAll : BOOL; SkipWeld : BOOL; END_VAR
VAR_OUTPUT RequestMain : DINT; Finished : BOOL; END_VAR
VAR Station : WeldingCell; END_VAR
Station(Confirmed := LastDone, Halt := HaltAll, OmitProcess := SkipWeld);
RequestMain := Station.Request;
Finished := Station.Complete;
END_PROGRAM
