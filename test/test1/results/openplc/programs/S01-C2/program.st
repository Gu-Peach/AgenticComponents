(* Input SHA-256
   tree.json  cd02157f7e67193bd58bf0cdc2270a2a012c44358a0fed4dec5be309f12df619
   obligations.json  e1b92391c4b2f6b00790ac445d805c41a7004be91d86eb25ce32b4a945a1bfbc
   plan.json  3430ecac6e9863fe640f6da7155e254ea79d539ab798360b31d60d6c2a35caf3
   scene.bundle.json  68dfe0b90807995599c2935fd3918ab66253a8cc6bc0e1b389dfdf4432a68cb6
   commands  f4aca4f77c98c94455c3cfd1f9da3b58cbaa5e74dc7326ddd2481a36b8e35f42
*)
(* Generated from ac-coordination-ir/0.4. One complete input frame advances one logical tick.
   1=seq, 2=bounded repeat, 3=parallel all-join, 4=invoke. Arrays are indexed by instance, not step number. *)
FUNCTION TBoth : INT
VAR_INPUT a, b : INT; END_VAR
IF (a=0) OR (b=0) THEN TBoth:=0;
ELSIF (a<0) OR (b<0) THEN TBoth:=-1;
ELSE TBoth:=1;
END_IF;
END_FUNCTION

FUNCTION TEither : INT
VAR_INPUT a, b : INT; END_VAR
IF (a=1) OR (b=1) THEN TEither:=1;
ELSIF (a<0) OR (b<0) THEN TEither:=-1;
ELSE TEither:=0;
END_IF;
END_FUNCTION

FUNCTION TNeg : INT
VAR_INPUT a : INT; END_VAR
IF a<0 THEN TNeg:=-1; ELSE TNeg:=1-a; END_IF;
END_FUNCTION

FUNCTION TSelect : INT
VAR_INPUT flag : BOOL; a,b : INT; END_VAR
IF flag THEN TSelect:=b; ELSE TSelect:=a; END_IF;
END_FUNCTION

(* Compare sortable binary64 words exactly, including equality at the tolerance. *)
FUNCTION TCompare : INT
VAR_INPUT rel,qa,a0,a1,a2,a3,qb,b0,b1,b2,b3 : INT; END_VAR
VAR above, equalValue : BOOL; END_VAR
above := (a0>b0) OR ((a0=b0) AND ((a1>b1) OR ((a1=b1) AND ((a2>b2) OR ((a2=b2) AND (a3>b3))))));
equalValue := (a0=b0) AND (a1=b1) AND (a2=b2) AND (a3=b3);
IF (qa<>1) OR (qb<>1) THEN TCompare:=-1;
ELSE
    CASE rel OF
        1: TCompare:=BOOL_TO_INT(equalValue);
        2: TCompare:=BOOL_TO_INT(NOT equalValue);
        3: TCompare:=BOOL_TO_INT(NOT above AND NOT equalValue);
        4: TCompare:=BOOL_TO_INT(NOT above);
        5: TCompare:=BOOL_TO_INT(above);
        6: TCompare:=BOOL_TO_INT(above OR equalValue);
        ELSE TCompare:=-1;
    END_CASE;
END_IF;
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
  opcode : ARRAY[0..80] OF INT := [
      0, 1, 2, 1, 4, 3, 2, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4,
      4, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 2, 1, 4, 4, 4,
      4, 4, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4, 4, 4, 1, 4, 4, 4,
      4, 4, 1, 4, 4, 4, 4, 4, 4
    ];
  firstChild : ARRAY[0..80] OF INT := [
      0, 2, 3, 4, 0, 6, 7, 8, 0, 0, 0, 0, 0, 14, 0, 0, 0, 0, 0, 20, 0, 0, 0, 0,
      0, 26, 0, 0, 0, 0, 0, 32, 0, 0, 0, 0, 0, 38, 0, 0, 0, 0, 0, 44, 45, 0, 0, 0,
      0, 0, 51, 0, 0, 0, 0, 0, 57, 0, 0, 0, 0, 0, 63, 0, 0, 0, 0, 0, 69, 0, 0, 0,
      0, 0, 75, 0, 0, 0, 0, 0, 0
    ];
  nextChild : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 5, 80, 43, 13, 9, 10, 11, 12, 0, 19, 15, 16, 17, 18, 0, 25, 21, 22, 23, 24,
      0, 31, 27, 28, 29, 30, 0, 37, 33, 34, 35, 36, 0, 0, 39, 40, 41, 42, 0, 0, 50, 46, 47, 48,
      49, 0, 56, 52, 53, 54, 55, 0, 62, 58, 59, 60, 61, 0, 68, 64, 65, 66, 67, 0, 74, 70, 71, 72,
      73, 0, 0, 76, 77, 78, 79, 0, 0
    ];
  ancestor : ARRAY[0..80] OF INT := [
      0, 0, 1, 2, 3, 3, 5, 6, 7, 7, 7, 7, 7, 6, 13, 13, 13, 13, 13, 6, 19, 19, 19, 19,
      19, 6, 25, 25, 25, 25, 25, 6, 31, 31, 31, 31, 31, 6, 37, 37, 37, 37, 37, 5, 43, 44, 44, 44,
      44, 44, 43, 50, 50, 50, 50, 50, 43, 56, 56, 56, 56, 56, 43, 62, 62, 62, 62, 62, 43, 68, 68, 68,
      68, 68, 43, 74, 74, 74, 74, 74, 3
    ];
  channel : ARRAY[0..80] OF INT := [
      0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
      1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2,
      2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
      2, 2, 2, 2, 2, 2, 2, 2, 1
    ];
  nodeSymbol : ARRAY[0..80] OF INT := [
      0, 1, 2, 3, 4, 10, 11, 12, 13, 19, 22, 26, 28, 12, 13, 19, 22, 26, 28, 12, 13, 19, 22, 26,
      28, 12, 13, 19, 22, 26, 28, 12, 13, 19, 22, 26, 28, 12, 13, 19, 22, 26, 28, 45, 46, 47, 52, 54,
      57, 58, 46, 47, 52, 54, 57, 58, 46, 47, 52, 54, 57, 58, 46, 47, 52, 54, 57, 58, 46, 47, 52, 54,
      57, 58, 46, 47, 52, 54, 57, 58, 74
    ];
  actor : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 5, 0, 0, 0, 14, 14, 23, 23, 23, 0, 14, 14, 23, 23, 23, 0, 14, 14, 23, 23,
      23, 0, 14, 14, 23, 23, 23, 0, 14, 14, 23, 23, 23, 0, 14, 14, 23, 23, 23, 0, 0, 48, 48, 55,
      55, 55, 0, 48, 48, 55, 55, 55, 0, 48, 48, 55, 55, 55, 0, 48, 48, 55, 55, 55, 0, 48, 48, 55,
      55, 55, 0, 48, 48, 55, 55, 55, 5
    ];
  behaviorId : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 6, 0, 0, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24, 27,
      29, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24, 27, 29, 0, 0, 15, 20, 24,
      27, 29, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24, 27, 29, 0, 15, 20, 24,
      27, 29, 0, 15, 20, 24, 27, 29, 6
    ];
  subject : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 7, 0, 0, 0, 16, 0, 25, 25, 0, 0, 30, 0, 32, 32, 0, 0, 33, 0, 35, 35,
      0, 0, 36, 0, 38, 38, 0, 0, 39, 0, 41, 41, 0, 0, 42, 0, 44, 44, 0, 0, 0, 49, 0, 56,
      56, 0, 0, 59, 0, 61, 61, 0, 0, 62, 0, 64, 64, 0, 0, 65, 0, 67, 67, 0, 0, 68, 0, 70,
      70, 0, 0, 71, 0, 73, 73, 0, 7
    ];
  payloadMaterial : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 0, 0, 0, 0, 16, 0, 0, 0, 0, 0, 30, 0, 0, 0, 0, 0, 33, 0, 0, 0,
      0, 0, 36, 0, 0, 0, 0, 0, 39, 0, 0, 0, 0, 0, 42, 0, 0, 0, 0, 0, 0, 49, 0, 0,
      0, 0, 0, 59, 0, 0, 0, 0, 0, 62, 0, 0, 0, 0, 0, 65, 0, 0, 0, 0, 0, 68, 0, 0,
      0, 0, 0, 71, 0, 0, 0, 0, 0
    ];
  materialId : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 8, 0, 0, 0, 16, 0, 16, 16, 0, 0, 30, 0, 30, 30, 0, 0, 33, 0, 33, 33,
      0, 0, 36, 0, 36, 36, 0, 0, 39, 0, 39, 39, 0, 0, 42, 0, 42, 42, 0, 0, 0, 49, 0, 49,
      49, 0, 0, 59, 0, 59, 59, 0, 0, 62, 0, 62, 62, 0, 0, 65, 0, 65, 65, 0, 0, 68, 0, 68,
      68, 0, 0, 71, 0, 71, 71, 0, 8
    ];
  originId : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 0, 0, 0, 0, 17, 0, 0, 0, 0, 0, 31, 0, 0, 0, 0, 0, 34, 0, 0, 0,
      0, 0, 37, 0, 0, 0, 0, 0, 40, 0, 0, 0, 0, 0, 43, 0, 0, 0, 0, 0, 0, 50, 0, 0,
      0, 0, 0, 60, 0, 0, 0, 0, 0, 63, 0, 0, 0, 0, 0, 66, 0, 0, 0, 0, 0, 69, 0, 0,
      0, 0, 0, 72, 0, 0, 0, 0, 0
    ];
  targetId : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 9, 0, 0, 0, 18, 21, 0, 0, 0, 0, 18, 21, 0, 0, 0, 0, 18, 21, 0, 0,
      0, 0, 18, 21, 0, 0, 0, 0, 18, 21, 0, 0, 0, 0, 18, 21, 0, 0, 0, 0, 0, 51, 53, 0,
      0, 0, 0, 51, 53, 0, 0, 0, 0, 51, 53, 0, 0, 0, 0, 51, 53, 0, 0, 0, 0, 51, 53, 0,
      0, 0, 0, 51, 53, 0, 0, 0, 75
    ];
  angleDeg : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, -1, 0, 0, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1, -1,
      -1, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1, -1, -1, 0, 0, -1, -1, -1,
      -1, -1, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1, -1, -1, 0, -1, -1, -1,
      -1, -1, 0, -1, -1, -1, -1, -1, -1
    ];
  commandId : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 1, 0, 0, 0, 2, 3, 4, 5, 6, 0, 7, 3, 8, 9, 6, 0, 10, 3, 11, 12,
      6, 0, 13, 3, 14, 15, 6, 0, 16, 3, 17, 18, 6, 0, 19, 3, 20, 21, 6, 0, 0, 22, 23, 24,
      25, 26, 0, 27, 23, 28, 29, 26, 0, 30, 23, 31, 32, 26, 0, 33, 23, 34, 35, 26, 0, 36, 23, 37,
      38, 26, 0, 39, 23, 40, 41, 26, 42
    ];
  keyStart : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 1, 0, 0, 0, 19, 22, 23, 26, 29, 0, 31, 34, 35, 38, 41, 0, 43, 46, 47, 50,
      53, 0, 55, 58, 59, 62, 65, 0, 67, 70, 71, 74, 77, 0, 79, 82, 83, 86, 89, 0, 0, 91, 94, 95,
      98, 101, 0, 103, 106, 107, 110, 113, 0, 115, 118, 119, 122, 125, 0, 127, 130, 131, 134, 137, 0, 139, 142, 143,
      146, 149, 0, 151, 154, 155, 158, 161, 163
    ];
  keyEnd : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 18, 0, 0, 0, 21, 22, 25, 28, 30, 0, 33, 34, 37, 40, 42, 0, 45, 46, 49, 52,
      54, 0, 57, 58, 61, 64, 66, 0, 69, 70, 73, 76, 78, 0, 81, 82, 85, 88, 90, 0, 0, 93, 94, 97,
      100, 102, 0, 105, 106, 109, 112, 114, 0, 117, 118, 121, 124, 126, 0, 129, 130, 133, 136, 138, 0, 141, 142, 145,
      148, 150, 0, 153, 154, 157, 160, 162, 180
    ];
  actionType : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 1, 0, 0, 0, 2, 3, 4, 5, 6, 0, 2, 3, 4, 5, 6, 0, 2, 3, 4, 5,
      6, 0, 2, 3, 4, 5, 6, 0, 2, 3, 4, 5, 6, 0, 2, 3, 4, 5, 6, 0, 0, 7, 8, 9,
      10, 11, 0, 7, 8, 9, 10, 11, 0, 7, 8, 9, 10, 11, 0, 7, 8, 9, 10, 11, 0, 7, 8, 9,
      10, 11, 0, 7, 8, 9, 10, 11, 1
    ];
  guarded : ARRAY[0..80] OF INT := [
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 1
    ];
  keyPool : ARRAY[0..180] OF INT := [
      0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 4, 6, 4, 19,
      20, 6, 19, 20, 6, 19, 20, 19, 4, 7, 4, 19, 20, 7, 19, 20, 7, 19, 20, 19, 4, 9, 4, 19,
      20, 9, 19, 20, 9, 19, 20, 19, 4, 10, 4, 19, 20, 10, 19, 20, 10, 19, 20, 19, 4, 11, 4, 19,
      20, 11, 19, 20, 11, 19, 20, 19, 4, 12, 4, 19, 20, 12, 19, 20, 12, 19, 20, 21, 5, 8, 5, 21,
      22, 8, 21, 22, 8, 21, 22, 21, 5, 13, 5, 21, 22, 13, 21, 22, 13, 21, 22, 21, 5, 14, 5, 21,
      22, 14, 21, 22, 14, 21, 22, 21, 5, 15, 5, 21, 22, 15, 21, 22, 15, 21, 22, 21, 5, 16, 5, 21,
      22, 16, 21, 22, 16, 21, 22, 21, 5, 17, 5, 21, 22, 17, 21, 22, 17, 21, 22, 1, 2, 3, 4, 5,
      6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18
    ];
  holder, waiter : ARRAY[0..22] OF INT;
  ticket, activation, cursorNode, requestNo, requestNode, outcome : ARRAY[0..80] OF INT;
  opened, deferred, finished, issued, accepted, stopped, cancelling : ARRAY[0..80] OF BOOL;
  born, sentAt : ARRAY[0..80] OF DINT;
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
  carrierOrder : ARRAY[0..1] OF INT := [
      0, 8
    ];
  memberId : ARRAY[0..12] OF INT := [
      0, 16, 30, 49, 33, 36, 39, 42, 59, 62, 65, 68, 71
    ];
  requiredDest : ARRAY[0..12] OF INT := [
      0, 77, 77, 78, 77, 77, 77, 77, 78, 78, 78, 78, 78
    ];
  requiredHandler : ARRAY[0..12] OF INT := [
      0, 14, 14, 48, 14, 14, 14, 14, 48, 48, 48, 48, 48
    ];
  memberFirst : ARRAY[0..79] OF INT := [
      0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0
    ];
  memberLast : ARRAY[0..79] OF INT := [
      0, 0, 0, 0, 0, 0, 0, 0, 12, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
      0, 0, 0, 0, 0, 0, 0, 0
    ];
  landed, routedBy, routedTo, departed : ARRAY[0..79] OF INT;
  receiptSeq, partNo, memberIx, palletCode, eventWord, eventNo, checkIx : INT;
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
                IF (laneIx <= 2) AND (rx[leafBase] <> liveNode[laneIx]) THEN frameCode := 1; END_IF;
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
                IF rx[6]=1 THEN
                    IF (rx[96]<0) OR (rx[96]>2) THEN frameCode:=3;
                    ELSE
                        FOR eventNo:=1 TO rx[96] DO
                            eventWord:=97+(eventNo-1)*6;
                            IF rx[eventWord]>receiptSeq THEN
                                IF (rx[eventWord]<>receiptSeq+1) OR (rx[eventWord+2]<>runTag) THEN frameCode:=4;
                                ELSE
                                    receiptSeq:=rx[eventWord];
                                    partNo:=rx[eventWord+3];
                                    IF (partNo<1) OR (partNo>79) THEN frameCode:=5;
                                    ELSIF rx[eventWord+1]=1 THEN
                                        landed[partNo]:=landed[partNo]+1;
                                        routedBy[partNo]:=rx[eventWord+4]; routedTo[partNo]:=rx[eventWord+5];
                                    ELSIF rx[eventWord+1]=2 THEN departed[partNo]:=departed[partNo]+1;
                                    END_IF;
                                END_IF;
                            END_IF;
                        END_FOR;
                    END_IF;
                END_IF;
                IF frameCode <> 0 THEN faultCode := 11; END_IF;
                IF (rx[2] = 1) AND (rootState <> 3) THEN rootState := 3; stopTick := logicalTick; END_IF;
                IF (rootState = 1) AND (faultCode = 0) THEN
                    pos := 1; goingUp := FALSE; counter := 0;
                    WHILE (pos > 0) AND (faultCode = 0) AND (counter < 167) DO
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
                                CASE actionType[pos] OF
                                    1: (* C2.transport_to_position *)
                                        (* C2/transport_to_position.ready *)
                                        readyT := TBoth(readyT, TBoth(TBoth(TCompare(1,BOOL_TO_INT(rx[leafBase+2]>0),rx[leafBase+2],0,0,0,1,76,0,0,0),rx[leafBase+3]),rx[leafBase+4]));
                                        (* C2/transport_to_position.motion_authorized *)
                                        authT := TBoth(authT, TBoth(BOOL_TO_INT(isGranted),rx[leafBase+5]));
                                        (* C2/transport_to_position.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(BOOL_TO_INT(accepted[pos]),TSelect(outcome[pos]=2,rx[leafBase+6],rx[leafBase+7])));
                                        (* C2/transport_to_position.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15],rx[leafBase+16],rx[leafBase+17])),rx[leafBase+18]),rx[leafBase+19]));
                                    2: (* R1.pick_and_place *)
                                        (* R1/pick_and_place.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(TBoth(TBoth(TBoth(TNeg(rx[leafBase+2]),TNeg(rx[leafBase+3])),TNeg(rx[leafBase+4])),rx[leafBase+5]),rx[leafBase+6]));
                                        (* R1/pick_and_place.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),TNeg(rx[leafBase+3])),rx[leafBase+7]));
                                        (* R1/pick_and_place.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TNeg(rx[leafBase+8])),rx[leafBase+9]));
                                    3: (* R1.move_to_pose *)
                                        (* R1/move_to_pose.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(TBoth(TNeg(rx[leafBase+2]),TNeg(rx[leafBase+3])),rx[leafBase+4]));
                                        (* R1/move_to_pose.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),TNeg(rx[leafBase+3])),rx[leafBase+5]));
                                        (* R1/move_to_pose.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+6],rx[leafBase+7],rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15])),TCompare(4,rx[leafBase+16],rx[leafBase+17],rx[leafBase+18],rx[leafBase+19],rx[leafBase+20],rx[leafBase+21],rx[leafBase+22],rx[leafBase+23],rx[leafBase+24],rx[leafBase+25])),rx[leafBase+26]));
                                    4: (* C4.transport_to_exit *)
                                        (* C4/transport_to_exit.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(rx[leafBase+2],rx[leafBase+3]));
                                        (* C4/transport_to_exit.pre_2 *)
                                        readyT := TBoth(readyT, rx[leafBase+4]);
                                        (* C4/transport_to_exit.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),TNeg(rx[leafBase+5])),TSelect(outcome[pos]=2,rx[leafBase+6],rx[leafBase+7])));
                                        (* C4/transport_to_exit.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15],rx[leafBase+16],rx[leafBase+17])),rx[leafBase+18]),rx[leafBase+19]));
                                    5: (* C4.release_material *)
                                        (* C4/release_material.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(TBoth(rx[leafBase+2],rx[leafBase+3]),TEither(TNeg(rx[leafBase+4]),TCompare(6,rx[leafBase+5],rx[leafBase+6],rx[leafBase+7],rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14]))));
                                        (* C4/release_material.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),rx[leafBase+15]),TBoth(BOOL_TO_INT(isGranted AND accepted[pos]),rx[leafBase+16])));
                                        (* C4/release_material.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),rx[leafBase+17]),TNeg(rx[leafBase+18])));
                                    6: (* C4.stop_conveying *)
                                        (* C4/stop_conveying.pre_1 *)
                                        readyT := TBoth(readyT, TEither(rx[leafBase+2],rx[leafBase+3]));
                                        (* C4/stop_conveying.pre_2 *)
                                        readyT := TBoth(readyT, TCompare(6,rx[leafBase+4],rx[leafBase+5],rx[leafBase+6],rx[leafBase+7],rx[leafBase+8],1,0,-32768,-32768,-32768));
                                        (* C4/stop_conveying.pre_3 *)
                                        readyT := TBoth(readyT, rx[leafBase+9]);
                                        (* C4/stop_conveying.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(BOOL_TO_INT(accepted[pos]),rx[leafBase+10]));
                                        (* C4/stop_conveying.completion *)
                                        finishT := TBoth(finishT, TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15],rx[leafBase+16],rx[leafBase+17],rx[leafBase+18],rx[leafBase+19],rx[leafBase+20])));
                                    7: (* R2.pick_and_place *)
                                        (* R2/pick_and_place.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(TBoth(TBoth(TBoth(TNeg(rx[leafBase+2]),TNeg(rx[leafBase+3])),TNeg(rx[leafBase+4])),rx[leafBase+5]),rx[leafBase+6]));
                                        (* R2/pick_and_place.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),TNeg(rx[leafBase+3])),rx[leafBase+7]));
                                        (* R2/pick_and_place.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TNeg(rx[leafBase+8])),rx[leafBase+9]));
                                    8: (* R2.move_to_pose *)
                                        (* R2/move_to_pose.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(TBoth(TNeg(rx[leafBase+2]),TNeg(rx[leafBase+3])),rx[leafBase+4]));
                                        (* R2/move_to_pose.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),TNeg(rx[leafBase+3])),rx[leafBase+5]));
                                        (* R2/move_to_pose.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+6],rx[leafBase+7],rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15])),TCompare(4,rx[leafBase+16],rx[leafBase+17],rx[leafBase+18],rx[leafBase+19],rx[leafBase+20],rx[leafBase+21],rx[leafBase+22],rx[leafBase+23],rx[leafBase+24],rx[leafBase+25])),rx[leafBase+26]));
                                    9: (* C3.transport_to_exit *)
                                        (* C3/transport_to_exit.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(rx[leafBase+2],rx[leafBase+3]));
                                        (* C3/transport_to_exit.pre_2 *)
                                        readyT := TBoth(readyT, rx[leafBase+4]);
                                        (* C3/transport_to_exit.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),TNeg(rx[leafBase+5])),TSelect(outcome[pos]=2,rx[leafBase+6],rx[leafBase+7])));
                                        (* C3/transport_to_exit.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15],rx[leafBase+16],rx[leafBase+17])),rx[leafBase+18]),rx[leafBase+19]));
                                    10: (* C3.release_material *)
                                        (* C3/release_material.pre_1 *)
                                        readyT := TBoth(readyT, TBoth(TBoth(rx[leafBase+2],rx[leafBase+3]),TEither(TNeg(rx[leafBase+4]),TCompare(6,rx[leafBase+5],rx[leafBase+6],rx[leafBase+7],rx[leafBase+8],rx[leafBase+9],rx[leafBase+10],rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14]))));
                                        (* C3/release_material.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(TBoth(BOOL_TO_INT(accepted[pos]),rx[leafBase+15]),TBoth(BOOL_TO_INT(isGranted AND accepted[pos]),rx[leafBase+16])));
                                        (* C3/release_material.completion *)
                                        finishT := TBoth(finishT, TBoth(TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),rx[leafBase+17]),TNeg(rx[leafBase+18])));
                                    11: (* C3.stop_conveying *)
                                        (* C3/stop_conveying.pre_1 *)
                                        readyT := TBoth(readyT, TEither(rx[leafBase+2],rx[leafBase+3]));
                                        (* C3/stop_conveying.pre_2 *)
                                        readyT := TBoth(readyT, TCompare(6,rx[leafBase+4],rx[leafBase+5],rx[leafBase+6],rx[leafBase+7],rx[leafBase+8],1,0,-32768,-32768,-32768));
                                        (* C3/stop_conveying.pre_3 *)
                                        readyT := TBoth(readyT, rx[leafBase+9]);
                                        (* C3/stop_conveying.sustaining *)
                                        sustainT := TBoth(sustainT, TBoth(BOOL_TO_INT(accepted[pos]),rx[leafBase+10]));
                                        (* C3/stop_conveying.completion *)
                                        finishT := TBoth(finishT, TBoth(BOOL_TO_INT(accepted[pos] AND (outcome[pos]=2)),TCompare(4,rx[leafBase+11],rx[leafBase+12],rx[leafBase+13],rx[leafBase+14],rx[leafBase+15],rx[leafBase+16],rx[leafBase+17],rx[leafBase+18],rx[leafBase+19],rx[leafBase+20])));
                                    ELSE readyT:=0; authT:=0; sustainT:=0; finishT:=0;
                                END_CASE;
                                isReady := readyT = 1;
                                isAuthorized := authT = 1;
                                isSafe := sustainT = 1;
                                isComplete := finishT = 1;
                                IF NOT issued[pos] THEN
                                    IF isReady AND isGranted AND isAuthorized THEN
                                        allowed := TRUE;
                                        IF enabled AND (guarded[pos]=1) THEN
                                            gateNode:=pos; palletCode:=materialId[pos];
                                            allowed:=(rx[6]=1) AND (memberFirst[palletCode]>0);
                                            FOR memberIx:=memberFirst[palletCode] TO memberLast[palletCode] DO
                                                IF allowed THEN
                                                    gateSeen:=gateSeen+1; partNo:=memberId[memberIx];
                                                    allowed:=(landed[partNo]=1) AND (routedBy[partNo]=requiredHandler[memberIx])
                                                        AND (routedTo[partNo]=requiredDest[memberIx]);
                                                END_IF;
                                            END_FOR;
                                            IF allowed THEN gateResult:=1; ELSE gateResult:=-1; END_IF;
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
                    IF counter >= 167 THEN faultCode := 11; END_IF;
                    IF finished[1] THEN rootState := 2; finalTick := logicalTick; END_IF;
                END_IF;
                IF (rootState = 2) AND (faultCode = 0) THEN
                    isFinal:=(rx[6]=1);
                    FOR checkIx:=109 TO 114 DO isFinal:=isFinal AND (rx[checkIx]=1); END_FOR;
                    FOR checkIx:=1 TO 12 DO
                        partNo:=memberId[checkIx];
                        isFinal:=isFinal AND (landed[partNo]=1) AND (routedBy[partNo]=requiredHandler[checkIx])
                            AND (routedTo[partNo]=requiredDest[checkIx]);
                    END_FOR;
                    FOR checkIx:=1 TO 1 DO
                        isFinal:=isFinal AND (departed[carrierOrder[checkIx]]=1);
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
