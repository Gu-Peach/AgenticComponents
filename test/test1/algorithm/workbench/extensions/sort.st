(* Per-item sequence is acquire, retreat, convey, release and stop. Two independent lanes join at empty-pallet exit. *)
FUNCTION_BLOCK SortLane
VAR_INPUT Enabled : BOOL; Quantity : DINT; Confirmed : DINT; Halt : BOOL; END_VAR
VAR_OUTPUT Request : DINT; Complete : BOOL; END_VAR
VAR NextStep : DINT := 1; END_VAR
IF Halt THEN
    Request := 0;
ELSIF Enabled AND NOT Complete THEN
    IF Request > 0 AND Confirmed = Request THEN
        NextStep := NextStep + 1;
    END_IF;
    IF NextStep > Quantity * 5 THEN
        Complete := TRUE;
        Request := 0;
    ELSE
        Request := NextStep;
    END_IF;
END_IF;
END_FUNCTION_BLOCK

PROGRAM Main
VAR_INPUT
    LastDone : DINT;
    DoneGray : DINT; DoneBrown : DINT;
    GrayQuantity : DINT; BrownQuantity : DINT;
    HaltAll : BOOL;
END_VAR
VAR_OUTPUT
    RequestMain : DINT; RequestGray : DINT; RequestBrown : DINT;
    Finished : BOOL;
END_VAR
VAR Phase : DINT := 1; GrayLane, BrownLane : SortLane; END_VAR
IF HaltAll THEN
    Phase := 0;
ELSIF Phase = 1 AND LastDone = 1 THEN
    Phase := 2;
ELSIF Phase = 3 AND LastDone = 2 THEN
    Phase := 4;
END_IF;
GrayLane(Enabled := Phase = 2, Quantity := GrayQuantity, Confirmed := DoneGray, Halt := HaltAll);
BrownLane(Enabled := Phase = 2, Quantity := BrownQuantity, Confirmed := DoneBrown, Halt := HaltAll);
IF Phase = 2 AND GrayLane.Complete AND BrownLane.Complete THEN Phase := 3; END_IF;
RequestGray := GrayLane.Request;
RequestBrown := BrownLane.Request;
RequestMain := 0;
IF Phase = 1 THEN RequestMain := 1; END_IF;
IF Phase = 3 THEN RequestMain := 2; END_IF;
Finished := Phase = 4;
END_PROGRAM
