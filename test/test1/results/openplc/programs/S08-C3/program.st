(* Input SHA-256
   tree.json  94c8209753dd03ce4737ff5bc3941e68d61dd45369e1f10313ae1184f546cb7b
   obligations.json  4064a4a53d74d4fed5653a05b9d1c6a0d5a57a3ea992d7ec69d19eeeeb9ba632
   plan.json  48f2b6ec13b5f3cb3e73a26b90bb8a47efffacc4696187452652252180404969
   scene.bundle.json  8c77e6e3b3bce48ed124802704c2f2c7c58189cce66ea791f067148999b4146d
   commands  6309e4c1e94a6a2f6d46e1708a053ab83eddf68d21f4504de98af253de61d2bd
*)
(* Generated from ac-coordination-ir/0.4. One complete input frame advances one logical tick.
   1=seq, 2=bounded repeat, 3=parallel all-join, 4=invoke. Arrays are indexed by instance, not step number. *)
FUNCTION AngleNear : BOOL
VAR_INPUT measured, referenceValue, tolerance : DINT; END_VAR
VAR delta : DINT; END_VAR
delta := ABS(measured - referenceValue);
AngleNear := (delta <= tolerance) OR (delta >= DINT#360000000 - tolerance);
END_FUNCTION

PROGRAM ACMain
VAR
  In000 AT %IW0 : INT;
  In001 AT %IW1 : INT;
  In002 AT %IW2 : INT;
  In003 AT %IW3 : INT;
  In004 AT %IW4 : INT;
  In005 AT %IW5 : INT;
  In006 AT %IW6 : INT;
  In007 AT %IW7 : INT;
  In008 AT %IW8 : INT;
  In009 AT %IW9 : INT;
  In010 AT %IW10 : INT;
  In011 AT %IW11 : INT;
  In012 AT %IW12 : INT;
  In013 AT %IW13 : INT;
  In014 AT %IW14 : INT;
  In015 AT %IW15 : INT;
  In016 AT %IW16 : INT;
  In017 AT %IW17 : INT;
  In018 AT %IW18 : INT;
  In019 AT %IW19 : INT;
  In020 AT %IW20 : INT;
  In021 AT %IW21 : INT;
  In022 AT %IW22 : INT;
  In023 AT %IW23 : INT;
  In024 AT %IW24 : INT;
  In025 AT %IW25 : INT;
  In026 AT %IW26 : INT;
  In027 AT %IW27 : INT;
  In028 AT %IW28 : INT;
  In029 AT %IW29 : INT;
  In030 AT %IW30 : INT;
  In031 AT %IW31 : INT;
  In032 AT %IW32 : INT;
  In033 AT %IW33 : INT;
  In034 AT %IW34 : INT;
  In035 AT %IW35 : INT;
  In036 AT %IW36 : INT;
  In037 AT %IW37 : INT;
  In038 AT %IW38 : INT;
  In039 AT %IW39 : INT;
  In040 AT %IW40 : INT;
  In041 AT %IW41 : INT;
  In042 AT %IW42 : INT;
  In043 AT %IW43 : INT;
  In044 AT %IW44 : INT;
  In045 AT %IW45 : INT;
  In046 AT %IW46 : INT;
  In047 AT %IW47 : INT;
  In048 AT %IW48 : INT;
  In049 AT %IW49 : INT;
  In050 AT %IW50 : INT;
  In051 AT %IW51 : INT;
  In052 AT %IW52 : INT;
  In053 AT %IW53 : INT;
  In054 AT %IW54 : INT;
  In055 AT %IW55 : INT;
  In056 AT %IW56 : INT;
  In057 AT %IW57 : INT;
  In058 AT %IW58 : INT;
  In059 AT %IW59 : INT;
  In060 AT %IW60 : INT;
  In061 AT %IW61 : INT;
  In062 AT %IW62 : INT;
  In063 AT %IW63 : INT;
  In064 AT %IW64 : INT;
  In065 AT %IW65 : INT;
  In066 AT %IW66 : INT;
  In067 AT %IW67 : INT;
  In068 AT %IW68 : INT;
  In069 AT %IW69 : INT;
  In070 AT %IW70 : INT;
  In071 AT %IW71 : INT;
  In072 AT %IW72 : INT;
  In073 AT %IW73 : INT;
  In074 AT %IW74 : INT;
  In075 AT %IW75 : INT;
  In076 AT %IW76 : INT;
  In077 AT %IW77 : INT;
  In078 AT %IW78 : INT;
  In079 AT %IW79 : INT;
  In080 AT %IW80 : INT;
  In081 AT %IW81 : INT;
  In082 AT %IW82 : INT;
  In083 AT %IW83 : INT;
  In084 AT %IW84 : INT;
  In085 AT %IW85 : INT;
  In086 AT %IW86 : INT;
  In087 AT %IW87 : INT;
  In088 AT %IW88 : INT;
  In089 AT %IW89 : INT;
  In090 AT %IW90 : INT;
  In091 AT %IW91 : INT;
  In092 AT %IW92 : INT;
  In093 AT %IW93 : INT;
  In094 AT %IW94 : INT;
  In095 AT %IW95 : INT;
  In096 AT %IW96 : INT;
  In097 AT %IW97 : INT;
  In098 AT %IW98 : INT;
  In099 AT %IW99 : INT;
  In100 AT %IW100 : INT;
  In101 AT %IW101 : INT;
  In102 AT %IW102 : INT;
  In103 AT %IW103 : INT;
  In104 AT %IW104 : INT;
  In105 AT %IW105 : INT;
  In106 AT %IW106 : INT;
  In107 AT %IW107 : INT;
  In108 AT %IW108 : INT;
  In109 AT %IW109 : INT;
  In110 AT %IW110 : INT;
  In111 AT %IW111 : INT;
  In112 AT %IW112 : INT;
  In113 AT %IW113 : INT;
  In114 AT %IW114 : INT;
  In115 AT %IW115 : INT;
  In116 AT %IW116 : INT;
  In117 AT %IW117 : INT;
  In118 AT %IW118 : INT;
  In119 AT %IW119 : INT;
  Out000 AT %QW0 : INT;
  Out001 AT %QW1 : INT;
  Out002 AT %QW2 : INT;
  Out003 AT %QW3 : INT;
  Out004 AT %QW4 : INT;
  Out005 AT %QW5 : INT;
  Out006 AT %QW6 : INT;
  Out007 AT %QW7 : INT;
  Out008 AT %QW8 : INT;
  Out009 AT %QW9 : INT;
  Out010 AT %QW10 : INT;
  Out011 AT %QW11 : INT;
  Out012 AT %QW12 : INT;
  Out013 AT %QW13 : INT;
  Out014 AT %QW14 : INT;
  Out015 AT %QW15 : INT;
  Out016 AT %QW16 : INT;
  Out017 AT %QW17 : INT;
  Out018 AT %QW18 : INT;
  Out019 AT %QW19 : INT;
  Out020 AT %QW20 : INT;
  Out021 AT %QW21 : INT;
  Out022 AT %QW22 : INT;
  Out023 AT %QW23 : INT;
  Out024 AT %QW24 : INT;
  Out025 AT %QW25 : INT;
  Out026 AT %QW26 : INT;
  Out027 AT %QW27 : INT;
  Out028 AT %QW28 : INT;
  Out029 AT %QW29 : INT;
  Out030 AT %QW30 : INT;
  Out031 AT %QW31 : INT;
  Out032 AT %QW32 : INT;
  Out033 AT %QW33 : INT;
  Out034 AT %QW34 : INT;
  Out035 AT %QW35 : INT;
  Out036 AT %QW36 : INT;
  Out037 AT %QW37 : INT;
  Out038 AT %QW38 : INT;
  Out039 AT %QW39 : INT;
  Out040 AT %QW40 : INT;
  Out041 AT %QW41 : INT;
  Out042 AT %QW42 : INT;
  Out043 AT %QW43 : INT;
  Out044 AT %QW44 : INT;
  Out045 AT %QW45 : INT;
  Out046 AT %QW46 : INT;
  Out047 AT %QW47 : INT;
  opcode : ARRAY[0..29] OF INT := [
      0, 2, 1, 4, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 4, 1,
      4, 4, 4, 4, 4, 4
    ];
  firstChild : ARRAY[0..29] OF INT := [
      0, 2, 3, 0, 0, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0, 0, 17, 0, 0, 0, 0, 0, 0, 24,
      0, 0, 0, 0, 0, 0
    ];
  nextChild : ARRAY[0..29] OF INT := [
      0, 0, 9, 4, 5, 6, 7, 8, 0, 16, 11, 12, 13, 14, 15, 0, 23, 18, 19, 20, 21, 22, 0, 0,
      25, 26, 27, 28, 29, 0
    ];
  ancestor : ARRAY[0..29] OF INT := [
      0, 0, 1, 2, 2, 2, 2, 2, 2, 1, 9, 9, 9, 9, 9, 9, 1, 16, 16, 16, 16, 16, 16, 1,
      23, 23, 23, 23, 23, 23
    ];
  channel : ARRAY[0..29] OF INT := [
      0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
      1, 1, 1, 1, 1, 1
    ];
  nodeSymbol : ARRAY[0..29] OF INT := [
      0, 1, 2, 3, 9, 12, 13, 16, 17, 2, 3, 9, 12, 13, 16, 17, 2, 3, 9, 12, 13, 16, 17, 2,
      3, 9, 12, 13, 16, 17
    ];
  actor : ARRAY[0..29] OF INT := [
      0, 0, 0, 4, 10, 10, 14, 10, 4, 0, 4, 10, 10, 14, 10, 4, 0, 4, 10, 10, 14, 10, 4, 0,
      4, 10, 10, 14, 10, 4
    ];
  behaviorId : ARRAY[0..29] OF INT := [
      0, 0, 0, 5, 11, 11, 15, 11, 5, 0, 5, 11, 11, 15, 11, 5, 0, 5, 11, 11, 15, 11, 5, 0,
      5, 11, 11, 15, 11, 5
    ];
  subject : ARRAY[0..29] OF INT := [
      0, 0, 0, 6, 0, 0, 6, 0, 6, 0, 18, 0, 0, 18, 0, 18, 0, 19, 0, 0, 19, 0, 19, 0,
      20, 0, 0, 20, 0, 20
    ];
  payloadMaterial : ARRAY[0..29] OF INT := [
      0, 0, 0, 6, 0, 0, 6, 0, 6, 0, 18, 0, 0, 18, 0, 18, 0, 19, 0, 0, 19, 0, 19, 0,
      20, 0, 0, 20, 0, 20
    ];
  materialId : ARRAY[0..29] OF INT := [
      0, 0, 0, 6, 6, 6, 6, 6, 6, 0, 18, 18, 18, 18, 18, 18, 0, 19, 19, 19, 19, 19, 19, 0,
      20, 20, 20, 20, 20, 20
    ];
  originId : ARRAY[0..29] OF INT := [
      0, 0, 0, 7, 0, 0, 0, 0, 8, 0, 7, 0, 0, 0, 0, 8, 0, 7, 0, 0, 0, 0, 8, 0,
      7, 0, 0, 0, 0, 8
    ];
  targetId : ARRAY[0..29] OF INT := [
      0, 0, 0, 8, 0, 0, 8, 0, 7, 0, 8, 0, 0, 8, 0, 7, 0, 8, 0, 0, 8, 0, 7, 0,
      8, 0, 0, 8, 0, 7
    ];
  angleDeg : ARRAY[0..29] OF INT := [
      0, 0, 0, -1, 30, 90, -1, 0, -1, 0, -1, 30, 90, -1, 0, -1, 0, -1, 30, 90, -1, 0, -1, 0,
      -1, 30, 90, -1, 0, -1
    ];
  commandId : ARRAY[0..29] OF INT := [
      0, 0, 0, 1, 2, 3, 4, 5, 6, 0, 7, 2, 3, 8, 5, 9, 0, 10, 2, 3, 11, 5, 12, 0,
      13, 2, 3, 14, 5, 15
    ];
  keyStart : ARRAY[0..29] OF INT := [
      0, 0, 0, 1, 6, 11, 16, 21, 26, 0, 31, 36, 41, 46, 51, 56, 0, 61, 66, 71, 76, 81, 86, 0,
      91, 96, 101, 106, 111, 116
    ];
  keyEnd : ARRAY[0..29] OF INT := [
      0, 0, 0, 5, 10, 15, 20, 25, 30, 0, 35, 40, 45, 50, 55, 60, 0, 65, 70, 75, 80, 85, 90, 0,
      95, 100, 105, 110, 115, 120
    ];
  actionType : ARRAY[0..29] OF INT := [
      0, 0, 0, 1, 2, 2, 3, 2, 1, 0, 1, 2, 2, 3, 2, 1, 0, 1, 2, 2, 3, 2, 1, 0,
      1, 2, 2, 3, 2, 1
    ];
  guarded : ARRAY[0..29] OF INT := [
      0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0,
      0, 0, 0, 0, 0, 1
    ];
  keyPool : ARRAY[0..120] OF INT := [
      0, 1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 1, 2, 3,
      4, 5, 1, 2, 3, 4, 5, 1, 2, 3, 4, 6, 1, 2, 3, 4, 6, 1, 2, 3, 4, 6, 1, 2,
      3, 4, 6, 1, 2, 3, 4, 6, 1, 2, 3, 4, 6, 1, 2, 3, 4, 7, 1, 2, 3, 4, 7, 1,
      2, 3, 4, 7, 1, 2, 3, 4, 7, 1, 2, 3, 4, 7, 1, 2, 3, 4, 7, 1, 2, 3, 4, 8,
      1, 2, 3, 4, 8, 1, 2, 3, 4, 8, 1, 2, 3, 4, 8, 1, 2, 3, 4, 8, 1, 2, 3, 4,
      8
    ];
  holder, waiter : ARRAY[0..8] OF INT;
  ticket, activation, cursorNode, requestNo, requestNode, outcome : ARRAY[0..29] OF INT;
  opened, deferred, finished, issued, accepted, stopped, cancelling : ARRAY[0..29] OF BOOL;
  born, sentAt : ARRAY[0..29] OF DINT;
  rx : ARRAY[0..119] OF INT;
  tx : ARRAY[0..47] OF INT;
  liveNode, previousNode, pulse : ARRAY[1..2] OF INT;
  gotStop : ARRAY[1..2] OF BOOL;
  rootState : INT := 1;
  faultCode, faultNode, runTag, guardMode, serial, serialReq, turn : INT;
  logicalTick : DINT := -1;
  finalTick, stopTick : DINT;
  stageLo, stageHi, pos, childNode, spawnA, spawnB, nodeNew, siblingNo, laneIx : INT;
  eventIx, wordIx, msgId, msgNode, feedbackKind, mismatchIx, resIx, resourceId, otherLane : INT;
  gateNode, gateSeen, gateResult, joined, frameCode : INT;
  counter, outBase, leafBase, refNode, s, t : INT;
  goingUp, isReady, isGranted, isAuthorized, isSafe, isComplete, isFinal, allowed, matchOk : BOOL;
  enabled, validFrame : BOOL;
  readyT, authT, sustainT, finishT : INT;
  opQty, opReq, delQty, delDest : ARRAY[0..24] OF INT;
  opStamped : ARRAY[0..24] OF BOOL;
  opAt, delAt : ARRAY[0..24] OF DINT;
  opSeries, delSeries, itemId, expectedPart, proofNode, jobIx : INT;
  docked, inCell, safeRest, linkOK, opValid : BOOL;
  actualAngle, receiptAngle : DINT;
  orderedParts : ARRAY[0..4] OF INT := [
      0, 6, 18, 19, 20
    ];
  orderedTargets : ARRAY[0..4] OF INT := [
      0, 7, 7, 7, 7
    ];
END_VAR

stageLo := In000;
stageHi := In001;
IF (stageLo <> Out000 OR stageHi <> Out001) AND (stageLo > 0) THEN
    validFrame := (stageLo = In118) AND (stageHi = In119)
        AND (In004 > 0) AND (In005 >= 0) AND (In005 <= 4);
    IF Out000 < 30000 THEN
        validFrame := validFrame AND (stageLo = Out000 + 1) AND (stageHi = Out001);
    ELSE
        validFrame := validFrame AND (stageLo = 1) AND (stageHi = Out001 + 1);
    END_IF;
    IF logicalTick >= 0 THEN
        validFrame := validFrame AND (In004 = runTag) AND (In003 = guardMode);
    END_IF;
    IF validFrame THEN
        rx[0] := In000;
        rx[1] := In001;
        rx[2] := In002;
        rx[3] := In003;
        rx[4] := In004;
        rx[5] := In005;
        rx[6] := In006;
        rx[7] := In007;
        rx[8] := In008;
        rx[9] := In009;
        rx[10] := In010;
        rx[11] := In011;
        rx[12] := In012;
        rx[13] := In013;
        rx[14] := In014;
        rx[15] := In015;
        rx[16] := In016;
        rx[17] := In017;
        rx[18] := In018;
        rx[19] := In019;
        rx[20] := In020;
        rx[21] := In021;
        rx[22] := In022;
        rx[23] := In023;
        rx[24] := In024;
        rx[25] := In025;
        rx[26] := In026;
        rx[27] := In027;
        rx[28] := In028;
        rx[29] := In029;
        rx[30] := In030;
        rx[31] := In031;
        rx[32] := In032;
        rx[33] := In033;
        rx[34] := In034;
        rx[35] := In035;
        rx[36] := In036;
        rx[37] := In037;
        rx[38] := In038;
        rx[39] := In039;
        rx[40] := In040;
        rx[41] := In041;
        rx[42] := In042;
        rx[43] := In043;
        rx[44] := In044;
        rx[45] := In045;
        rx[46] := In046;
        rx[47] := In047;
        rx[48] := In048;
        rx[49] := In049;
        rx[50] := In050;
        rx[51] := In051;
        rx[52] := In052;
        rx[53] := In053;
        rx[54] := In054;
        rx[55] := In055;
        rx[56] := In056;
        rx[57] := In057;
        rx[58] := In058;
        rx[59] := In059;
        rx[60] := In060;
        rx[61] := In061;
        rx[62] := In062;
        rx[63] := In063;
        rx[64] := In064;
        rx[65] := In065;
        rx[66] := In066;
        rx[67] := In067;
        rx[68] := In068;
        rx[69] := In069;
        rx[70] := In070;
        rx[71] := In071;
        rx[72] := In072;
        rx[73] := In073;
        rx[74] := In074;
        rx[75] := In075;
        rx[76] := In076;
        rx[77] := In077;
        rx[78] := In078;
        rx[79] := In079;
        rx[80] := In080;
        rx[81] := In081;
        rx[82] := In082;
        rx[83] := In083;
        rx[84] := In084;
        rx[85] := In085;
        rx[86] := In086;
        rx[87] := In087;
        rx[88] := In088;
        rx[89] := In089;
        rx[90] := In090;
        rx[91] := In091;
        rx[92] := In092;
        rx[93] := In093;
        rx[94] := In094;
        rx[95] := In095;
        rx[96] := In096;
        rx[97] := In097;
        rx[98] := In098;
        rx[99] := In099;
        rx[100] := In100;
        rx[101] := In101;
        rx[102] := In102;
        rx[103] := In103;
        rx[104] := In104;
        rx[105] := In105;
        rx[106] := In106;
        rx[107] := In107;
        rx[108] := In108;
        rx[109] := In109;
        rx[110] := In110;
        rx[111] := In111;
        rx[112] := In112;
        rx[113] := In113;
        rx[114] := In114;
        rx[115] := In115;
        rx[116] := In116;
        rx[117] := In117;
        rx[118] := In118;
        rx[119] := In119;
        IF (In000 = stageLo) AND (In001 = stageHi) AND (rx[118] = stageLo) AND (rx[119] = stageHi) THEN
            logicalTick := logicalTick + 1;
            IF logicalTick = 0 THEN
                runTag := rx[4];
                guardMode := rx[3];
                enabled := guardMode = 1;
                serial := 1;
                activation[1] := serial;
                born[1] := logicalTick;
            END_IF;
            gateNode := 0; gateSeen := 0; gateResult := 0; mismatchIx := 0; joined := 0; frameCode := 0;
            FOR laneIx := 1 TO 2 DO
                pulse[laneIx] := 0;
                previousNode[laneIx] := liveNode[laneIx];
                leafBase := 40 + (laneIx-1)*28;
                gotStop[laneIx] := rx[leafBase+1] = 1;
                IF (laneIx <= 1) AND (rx[leafBase] <> liveNode[laneIx]) THEN frameCode := 1; END_IF;
            END_FOR;
            IF rootState <= 3 THEN
                (* Correlate every receipt before evaluating any transition. *)
                FOR eventIx := 1 TO rx[5] DO
                    wordIx := 8 + (eventIx-1)*8;
                    msgId := rx[wordIx];
                    IF (msgId >= 1) AND (msgId <= serialReq) AND (rx[wordIx+6] = runTag) THEN
                        msgNode := requestNode[msgId];
                        feedbackKind := rx[wordIx+7];
                        IF (msgNode > 0) AND issued[msgNode] THEN
                            matchOk := (rx[wordIx+1] = activation[msgNode]) AND (rx[wordIx+2] = nodeSymbol[msgNode])
                                AND (rx[wordIx+3] = actor[msgNode])
                                AND ((rx[wordIx+4] = 0) OR (rx[wordIx+4] = subject[msgNode]))
                                AND ((rx[wordIx+5] = 0) OR (rx[wordIx+5] = payloadMaterial[msgNode]));
                            IF NOT matchOk THEN
                                faultCode := 10; faultNode := msgNode; mismatchIx := eventIx;
                            ELSIF feedbackKind = 1 THEN
                                IF (outcome[msgNode] = 0) AND NOT stopped[msgNode] THEN accepted[msgNode] := TRUE; END_IF;
                            ELSIF feedbackKind = 4 THEN
                                stopped[msgNode] := TRUE;
                            ELSIF (feedbackKind = 2) OR (feedbackKind = 3) THEN
                                IF ((feedbackKind = 2) AND NOT accepted[msgNode]) OR
                                    ((outcome[msgNode] <> 0) AND (outcome[msgNode] <> feedbackKind)) THEN
                                    faultCode := 10; faultNode := msgNode;
                                ELSIF (feedbackKind = 2) AND (outcome[msgNode] = 2) THEN
                                    FOR s := 1 TO 2 DO
                                        t := liveNode[s];
                                        IF (t <> 0) AND (t <> msgNode) AND (actor[t] = actor[msgNode])
                                          AND issued[t] AND accepted[t] AND NOT stopped[t] AND (outcome[t] = 0)
                                        THEN mismatchIx := eventIx; END_IF;
                                    END_FOR;
                                ELSE
                                    outcome[msgNode] := feedbackKind;
                                END_IF;
                            ELSE frameCode := 2;
                            END_IF;
                        END_IF;
                    END_IF;
                END_FOR;
                actualAngle := INT_TO_DINT(rx[51])*DINT#20000 + INT_TO_DINT(rx[52]);
                receiptAngle := INT_TO_DINT(rx[59])*DINT#20000 + INT_TO_DINT(rx[60]);
                IF rx[6] = 1 THEN
                    IF rx[75] > opSeries THEN
                        itemId := rx[62];
                        IF (rx[75] <> opSeries+1) OR (itemId < 1) OR (itemId > 24) THEN frameCode := 3;
                        ELSE
                            opSeries := rx[75];
                            IF rx[64] = 21 THEN
                                opQty[itemId] := opQty[itemId]+1;
                                opReq[itemId] := rx[61];
                                opAt[itemId] := INT_TO_DINT(rx[69])*DINT#20000+INT_TO_DINT(rx[70]);
                                opStamped[itemId] := (rx[63]=14) AND (rx[65]=8) AND
                                    (rx[66]=22) AND (rx[67]=23) AND (rx[68]>0) AND (opAt[itemId]<=logicalTick);
                            END_IF;
                        END_IF;
                    END_IF;
                    IF rx[76] > delSeries THEN
                        itemId := rx[71];
                        IF (rx[76] <> delSeries+1) OR (itemId < 1) OR (itemId > 24) THEN frameCode := 4;
                        ELSE
                            delSeries := rx[76]; delQty[itemId] := delQty[itemId]+1;
                            delDest[itemId] := rx[72];
                            delAt[itemId] := INT_TO_DINT(rx[73])*DINT#20000+INT_TO_DINT(rx[74]);
                        END_IF;
                    END_IF;
                END_IF;
                IF frameCode <> 0 THEN faultCode := 11; END_IF;
                IF (rx[2] = 1) AND (rootState <> 3) THEN rootState := 3; stopTick := logicalTick; END_IF;
                IF (rootState = 1) AND (faultCode = 0) THEN
                    pos := 1; goingUp := FALSE; counter := 0;
                    WHILE (pos > 0) AND (faultCode = 0) AND (counter < 65) DO
                        counter := counter + 1;
                        spawnA := 0; spawnB := 0;
                        IF NOT goingUp THEN
                            IF opcode[pos] = 4 THEN
                                laneIx := channel[pos];
                                leafBase := 40 + (laneIx-1)*28;
                                IF requestNo[pos] = 0 THEN
                                    serialReq := serialReq + 1; requestNo[pos] := serialReq;
                                    requestNode[serialReq] := pos;
                                END_IF;
                                isGranted := issued[pos];
                                IF NOT issued[pos] THEN
                                    (* Preflight all keys before taking any. Earlier waiters have priority. *)
                                    isGranted := TRUE;
                                    FOR resIx := keyStart[pos] TO keyEnd[pos] DO
                                        resourceId := keyPool[resIx];
                                        IF (holder[resourceId] <> 0) OR
                                            ((waiter[resourceId] <> 0) AND (waiter[resourceId] <> pos)
                                             AND ((ticket[pos] = 0) OR (ticket[waiter[resourceId]] < ticket[pos])))
                                        THEN isGranted := FALSE; END_IF;
                                    END_FOR;
                                END_IF;
                                readyT := 1; authT := 1; sustainT := 1; finishT := 1;
                                (* The adapter reports measurements, never pass/fail for these four phases. *)
                                expectedPart := materialId[pos];
                                linkOK := (rx[6] = 1) AND (rx[50] = 1);
                                safeRest := (rx[6] = 1) AND (rx[42] = expectedPart) AND (expectedPart > 0)
                                    AND (rx[45]=1) AND (rx[46]=1) AND (rx[43]=0) AND (rx[49]=1);
                                inCell := (rx[44] = expectedPart) AND (rx[47]=1);
                                docked := AngleNear(actualAngle, DINT#0, DINT#1000000);
                                IF actor[pos] = 10 THEN
                                    readyT := BOOL_TO_INT(safeRest AND inCell);
                                    sustainT := BOOL_TO_INT(linkOK AND (rx[45]=1) AND (rx[46]=1) AND (rx[47]=1));
                                    finishT := BOOL_TO_INT((rx[6]=1) AND (rx[49]=1) AND (rx[57]=requestNo[pos]) AND (rx[58]=expectedPart)
                                        AND AngleNear(receiptAngle,INT_TO_DINT(angleDeg[pos])*DINT#1000000,DINT#1000000));
                                ELSIF actor[pos] = 14 THEN
                                    readyT := BOOL_TO_INT(safeRest AND inCell AND (opQty[expectedPart]=0)
                                        AND AngleNear(actualAngle,DINT#90000000,DINT#1000000));
                                    sustainT := BOOL_TO_INT(linkOK AND (rx[45]=1) AND (rx[49]=1) AND inCell);
                                    finishT := BOOL_TO_INT((rx[6]=1) AND (rx[46]=1) AND (rx[61]=requestNo[pos]) AND (rx[62]=expectedPart));
                                ELSIF actor[pos] = 4 THEN
                                    readyT := BOOL_TO_INT(safeRest AND docked AND (((originId[pos]=8) AND inCell)
                                        OR ((originId[pos]<>8) AND (rx[48]=1) AND (rx[44]=0))));
                                    sustainT := BOOL_TO_INT(linkOK AND (rx[46]=1) AND (rx[49]=1));
                                    finishT := BOOL_TO_INT((rx[6]=1) AND (rx[45]=1) AND (rx[43]=0) AND (rx[53]=requestNo[pos])
                                        AND (rx[54]=expectedPart) AND (rx[55]=originId[pos]) AND (rx[56]=targetId[pos]));
                                ELSE readyT := 0; sustainT := 0; finishT := 0;
                                END_IF;
                                authT := BOOL_TO_INT((readyT=1) AND isGranted);
                                isReady := readyT = 1;
                                isAuthorized := authT = 1;
                                isSafe := sustainT = 1;
                                isComplete := finishT = 1;
                                IF NOT issued[pos] THEN
                                    IF isReady AND isGranted AND isAuthorized THEN
                                        allowed := TRUE;
                                        IF enabled AND (guarded[pos]=1) THEN
                                            gateNode := pos; gateSeen := 1; itemId := materialId[pos];
                                            allowed := (opQty[itemId]=1) AND (rx[44]=itemId) AND opStamped[itemId];
                                            proofNode := 0;
                                            IF (opReq[itemId]>0) AND (opReq[itemId]<=serialReq) THEN proofNode := requestNode[opReq[itemId]]; END_IF;
                                            allowed := allowed AND (proofNode>0) AND (materialId[proofNode]=itemId)
                                                AND (actor[proofNode]=14) AND (behaviorId[proofNode]=15)
                                                AND (outcome[proofNode]=2) AND finished[proofNode];
                                            IF allowed THEN gateResult := 1; ELSE gateResult := -1; END_IF;
                                        END_IF;
                                        IF allowed THEN
                                            FOR resIx := keyStart[pos] TO keyEnd[pos] DO
                                                resourceId := keyPool[resIx];
                                                holder[resourceId] := pos;
                                                IF waiter[resourceId] = pos THEN waiter[resourceId] := 0; END_IF;
                                            END_FOR;
                                            issued[pos] := TRUE; sentAt[pos] := logicalTick;
                                            pulse[laneIx] := 1;
                                        ELSE faultCode := 8;
                                        END_IF;
                                    ELSE
                                        IF isReady AND NOT isGranted THEN
                                            IF ticket[pos] = 0 THEN turn := turn + 1; ticket[pos] := turn; END_IF;
                                            FOR resIx := keyStart[pos] TO keyEnd[pos] DO
                                                resourceId := keyPool[resIx];
                                                IF waiter[resourceId] = 0 THEN waiter[resourceId] := pos; END_IF;
                                            END_FOR;
                                        ELSE
                                            ticket[pos] := 0;
                                            FOR resIx := keyStart[pos] TO keyEnd[pos] DO
                                                resourceId := keyPool[resIx];
                                                IF waiter[resourceId] = pos THEN waiter[resourceId] := 0; END_IF;
                                            END_FOR;
                                        END_IF;
                                        IF logicalTick - born[pos] >= 1800 THEN
                                            IF NOT isReady THEN faultCode := 1;
                                            ELSIF NOT isGranted THEN faultCode := 2;
                                            ELSE faultCode := 3;
                                            END_IF;
                                        END_IF;
                                    END_IF;
                                ELSIF outcome[pos] = 3 THEN faultCode := 7;
                                ELSIF NOT accepted[pos] THEN
                                    IF logicalTick - sentAt[pos] >= 1800 THEN faultCode := 4; END_IF;
                                ELSIF NOT isSafe THEN faultCode := 5;
                                ELSIF (outcome[pos] = 2) AND isComplete THEN
                                    FOR resIx := keyStart[pos] TO keyEnd[pos] DO holder[keyPool[resIx]] := 0; END_FOR;
                                    finished[pos] := TRUE; liveNode[laneIx] := 0; pulse[laneIx] := 4;
                                ELSIF logicalTick - sentAt[pos] >= 7200 THEN faultCode := 6;
                                END_IF;
                                IF faultCode <> 0 THEN faultNode := pos; END_IF;
                                goingUp := TRUE;
                            ELSIF NOT opened[pos] THEN
                                opened[pos] := TRUE; cursorNode[pos] := firstChild[pos]; spawnA := cursorNode[pos];
                                IF opcode[pos] = 3 THEN spawnB := nextChild[spawnA]; END_IF;
                                goingUp := TRUE;
                            ELSIF (opcode[pos] = 2) AND deferred[pos] THEN
                                deferred[pos] := FALSE; cursorNode[pos] := nextChild[cursorNode[pos]];
                                spawnA := cursorNode[pos];
                                IF spawnA = 0 THEN finished[pos] := TRUE; END_IF;
                                goingUp := TRUE;
                            ELSE
                                childNode := cursorNode[pos];
                                IF (opcode[pos] = 3) AND finished[childNode] THEN childNode := nextChild[childNode]; END_IF;
                                pos := childNode;
                            END_IF;
                        ELSE
                            childNode := pos; pos := ancestor[childNode];
                            IF pos > 0 THEN
                                IF opcode[pos] = 3 THEN
                                    refNode := nextChild[childNode];
                                    IF (refNode <> 0) AND NOT finished[refNode] THEN
                                        pos := refNode; goingUp := FALSE;
                                    ELSE
                                        finished[pos] := finished[firstChild[pos]] AND finished[nextChild[firstChild[pos]]];
                                        IF finished[pos] THEN joined := pos; END_IF;
                                    END_IF;
                                ELSIF finished[childNode] THEN
                                    IF opcode[pos] = 2 THEN deferred[pos] := TRUE;
                                    ELSE
                                        cursorNode[pos] := nextChild[childNode]; spawnA := cursorNode[pos];
                                        IF spawnA = 0 THEN finished[pos] := TRUE; END_IF;
                                    END_IF;
                                END_IF;
                            END_IF;
                        END_IF;
                        (* A new activation becomes visitable on the following logical tick. *)
                        FOR siblingNo := 1 TO 2 DO
                            IF siblingNo = 1 THEN nodeNew := spawnA; ELSE nodeNew := spawnB; END_IF;
                            IF nodeNew > 0 THEN
                                serial := serial + 1; activation[nodeNew] := serial; born[nodeNew] := logicalTick;
                                IF opcode[nodeNew] = 4 THEN
                                    IF liveNode[channel[nodeNew]] <> 0 THEN faultCode := 11; END_IF;
                                    liveNode[channel[nodeNew]] := nodeNew;
                                END_IF;
                            END_IF;
                        END_FOR;
                    END_WHILE;
                    IF counter >= 65 THEN faultCode := 11; END_IF;
                    IF finished[1] THEN rootState := 2; finalTick := logicalTick; END_IF;
                END_IF;
                IF (rootState = 2) AND (faultCode = 0) THEN
                    isFinal := (rx[6]=1) AND (rx[42]=0) AND (rx[43]=0) AND (rx[44]=0)
                        AND (rx[45]=1) AND (rx[46]=1) AND (rx[49]=1);
                    FOR jobIx := 1 TO 4 DO
                        itemId := orderedParts[jobIx];
                        isFinal := isFinal AND (opQty[itemId]=1) AND opStamped[itemId] AND (delQty[itemId]=1)
                            AND (delDest[itemId]=orderedTargets[jobIx]) AND (opAt[itemId]<=delAt[itemId]);
                    END_FOR;
                    IF isFinal THEN rootState := 4;
                    ELSIF logicalTick - finalTick >= 1800 THEN faultCode := 9;
                    END_IF;
                END_IF;
                IF (faultCode <> 0) AND (rootState <> 3) THEN rootState := 3; stopTick := logicalTick; END_IF;
                IF rootState = 3 THEN
                    FOR laneIx := 1 TO 2 DO
                        pos := liveNode[laneIx];
                        IF pos > 0 THEN
                            IF issued[pos] AND NOT cancelling[pos] THEN
                                pulse[laneIx] := pulse[laneIx] + 2; cancelling[pos] := TRUE;
                            END_IF;
                            IF NOT issued[pos] OR (stopped[pos] AND gotStop[laneIx]) THEN
                                FOR resIx := keyStart[pos] TO keyEnd[pos] DO
                                    resourceId := keyPool[resIx];
                                    IF holder[resourceId] = pos THEN holder[resourceId] := 0; END_IF;
                                    IF waiter[resourceId] = pos THEN waiter[resourceId] := 0; END_IF;
                                END_FOR;
                                IF issued[pos] THEN pulse[laneIx] := pulse[laneIx] + 8; END_IF;
                                liveNode[laneIx] := 0;
                            END_IF;
                        END_IF;
                    END_FOR;
                    IF (liveNode[1] = 0) AND (liveNode[2] = 0) THEN
                        IF faultCode = 0 THEN rootState := 6; ELSE rootState := 5; END_IF;
                    ELSIF logicalTick - stopTick >= 1800 THEN rootState := 7;
                    END_IF;
                END_IF;
            END_IF;
            tx[0] := stageLo; tx[1] := stageHi;
            tx[2] := rootState; tx[3] := faultCode; tx[4] := faultNode; tx[5] := mismatchIx;
            tx[6] := gateNode; tx[7] := gateResult; tx[8] := gateSeen; tx[9] := joined;
            tx[10] := serial; tx[11] := frameCode;
            FOR laneIx := 1 TO 2 DO
                outBase := 12 + (laneIx-1)*18;
                s := liveNode[laneIx]; t := previousNode[laneIx];
                tx[outBase] := s; tx[outBase+1] := activation[s]; tx[outBase+2] := requestNo[s];
                tx[outBase+3] := BOOL_TO_INT(issued[s]); tx[outBase+4] := BOOL_TO_INT(accepted[s]); tx[outBase+5] := outcome[s];
                tx[outBase+6] := t; tx[outBase+7] := activation[t]; tx[outBase+8] := requestNo[t];
                tx[outBase+9] := pulse[laneIx]; tx[outBase+10] := actor[t]; tx[outBase+11] := behaviorId[t];
                tx[outBase+12] := subject[t]; tx[outBase+13] := materialId[t]; tx[outBase+14] := originId[t];
                tx[outBase+15] := targetId[t]; tx[outBase+16] := angleDeg[t]; tx[outBase+17] := commandId[t];
            END_FOR;
            Out002 := tx[2];
            Out003 := tx[3];
            Out004 := tx[4];
            Out005 := tx[5];
            Out006 := tx[6];
            Out007 := tx[7];
            Out008 := tx[8];
            Out009 := tx[9];
            Out010 := tx[10];
            Out011 := tx[11];
            Out012 := tx[12];
            Out013 := tx[13];
            Out014 := tx[14];
            Out015 := tx[15];
            Out016 := tx[16];
            Out017 := tx[17];
            Out018 := tx[18];
            Out019 := tx[19];
            Out020 := tx[20];
            Out021 := tx[21];
            Out022 := tx[22];
            Out023 := tx[23];
            Out024 := tx[24];
            Out025 := tx[25];
            Out026 := tx[26];
            Out027 := tx[27];
            Out028 := tx[28];
            Out029 := tx[29];
            Out030 := tx[30];
            Out031 := tx[31];
            Out032 := tx[32];
            Out033 := tx[33];
            Out034 := tx[34];
            Out035 := tx[35];
            Out036 := tx[36];
            Out037 := tx[37];
            Out038 := tx[38];
            Out039 := tx[39];
            Out040 := tx[40];
            Out041 := tx[41];
            Out042 := tx[42];
            Out043 := tx[43];
            Out044 := tx[44];
            Out045 := tx[45];
            Out046 := tx[46];
            Out047 := tx[47];
            Out001 := tx[1];
            Out000 := tx[0];
        END_IF;
    END_IF;
END_IF;
END_PROGRAM

CONFIGURATION Config0
    RESOURCE Res0 ON PLC
        TASK Control(INTERVAL := T#5ms, PRIORITY := 1);
        PROGRAM MainInst WITH Control : ACMain;
    END_RESOURCE
END_CONFIGURATION
