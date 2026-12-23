with process('S11', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'material': 'Door01', 'input': 'DoorRack.Door01', 'target': 'C2.exit'}, {'material': 'Left01', 'input': 'BraceRack.Left01', 'target': 'T1.load'}, {'material': 'Right01', 'input': 'BraceRack.Right01', 'target': 'T1.load'}, {'material': 'Door02', 'input': 'DoorRack.Door02', 'target': 'C2.exit'}, {'material': 'Left02', 'input': 'BraceRack.Left02', 'target': 'T1.load'}, {'material': 'Right02', 'input': 'BraceRack.Right02', 'target': 'T1.load'}, {'material': 'Door03', 'input': 'DoorRack.Door03', 'target': 'C2.exit'}, {'material': 'Left03', 'input': 'BraceRack.Left03', 'target': 'T1.load'}, {'material': 'Right03', 'input': 'BraceRack.Right03', 'target': 'T1.load'}, {'material': 'Door04', 'input': 'DoorRack.Door04', 'target': 'C2.exit'}, {'material': 'Left04', 'input': 'BraceRack.Left04', 'target': 'T1.load'}, {'material': 'Right04', 'input': 'BraceRack.Right04', 'target': 'T1.load'}, {'material': 'Door05', 'input': 'DoorRack.Door05', 'target': 'C2.exit'}, {'material': 'Left05', 'input': 'BraceRack.Left05', 'target': 'T1.load'}, {'material': 'Right05', 'input': 'BraceRack.Right05', 'target': 'T1.load'}, {'material': 'Door06', 'input': 'DoorRack.Door06', 'target': 'C2.exit'}, {'material': 'Left06', 'input': 'BraceRack.Left06', 'target': 'T1.load'}, {'material': 'Right06', 'input': 'BraceRack.Right06', 'target': 'T1.load'}, {'material': 'Door07', 'input': 'DoorRack.Door07', 'target': 'C2.exit'}, {'material': 'Left07', 'input': 'BraceRack.Left07', 'target': 'T1.load'}, {'material': 'Right07', 'input': 'BraceRack.Right07', 'target': 'T1.load'}, {'material': 'Door08', 'input': 'DoorRack.Door08', 'target': 'C2.exit'}, {'material': 'Left08', 'input': 'BraceRack.Left08', 'target': 'T1.load'}, {'material': 'Right08', 'input': 'BraceRack.Right08', 'target': 'T1.load'}, {'material': 'Door09', 'input': 'DoorRack.Door09', 'target': 'C2.exit'}, {'material': 'Left09', 'input': 'BraceRack.Left09', 'target': 'T1.load'}, {'material': 'Right09', 'input': 'BraceRack.Right09', 'target': 'T1.load'}, {'material': 'Door10', 'input': 'DoorRack.Door10', 'target': 'C2.exit'}, {'material': 'Left10', 'input': 'BraceRack.Left10', 'target': 'T1.load'}, {'material': 'Right10', 'input': 'BraceRack.Right10', 'target': 'T1.load'}], pallets=[]), goal='./task-spec.json'):
    with seq('edit_seq_1'):
        invoke('H1_carry_material_1', H1, 'carry_material', payload=payload('H1.carry_material', material=Door04, source=DoorRack.Door04, target=T1.load, grasp='grip'))
        invoke('H1_carry_material_2', H1, 'carry_material', payload=payload('H1.carry_material', material=Left04, source=BraceRack.Left04, target=T1.load, grasp='grip'))
        invoke('H1_carry_material_3', H1, 'carry_material', payload=payload('H1.carry_material', material=Right04, source=BraceRack.Right04, target=T1.load, grasp='grip'))
        invoke('T1_rotate_to_station_1', T1, 'rotate_to_station', angleTag=quantity(90, '°'))
        with par('edit_par_1', join='all'):
            with seq('edit_seq_3'):
                invoke('H1_carry_material_4', H1, 'carry_material', payload=payload('H1.carry_material', material=Door10, source=DoorRack.Door10, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_5', H1, 'carry_material', payload=payload('H1.carry_material', material=Left10, source=BraceRack.Left10, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_6', H1, 'carry_material', payload=payload('H1.carry_material', material=Right10, source=BraceRack.Right10, target=T1.load, grasp='grip'))
            invoke('R1_process_material_1', R1, 'process_material', payload=payload('R1.process_material', material=Door04, station=T1.first, tool='torch', process='work'))
        invoke('T1_rotate_to_station_8', T1, 'rotate_to_station', angleTag=quantity(180, '°'))
        with par('edit_par_2', join='all'):
            with seq('edit_seq_4'):
                invoke('H1_carry_material_7', H1, 'carry_material', payload=payload('H1.carry_material', material=Door07, source=DoorRack.Door07, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_8', H1, 'carry_material', payload=payload('H1.carry_material', material=Left07, source=BraceRack.Left07, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_9', H1, 'carry_material', payload=payload('H1.carry_material', material=Right07, source=BraceRack.Right07, target=T1.load, grasp='grip'))
            invoke('R1_process_material_2', R1, 'process_material', payload=payload('R1.process_material', material=Door10, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_1', R2, 'process_material', payload=payload('R2.process_material', material=Left04, station=T1.second, tool='torch', process='work'))
        invoke('T1_rotate_to_station_4', T1, 'rotate_to_station', angleTag=quantity(270, '°'))
        with par('edit_par_3', join='all'):
            with seq('edit_seq_5'):
                invoke('H1_carry_material_10', H1, 'carry_material', payload=payload('H1.carry_material', material=Door01, source=DoorRack.Door01, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_11', H1, 'carry_material', payload=payload('H1.carry_material', material=Left01, source=BraceRack.Left01, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_12', H1, 'carry_material', payload=payload('H1.carry_material', material=Right01, source=BraceRack.Right01, target=T1.load, grasp='grip'))
            invoke('R1_process_material_3', R1, 'process_material', payload=payload('R1.process_material', material=Door07, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_2', R2, 'process_material', payload=payload('R2.process_material', material=Left10, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_6'):
                invoke('R3_pick_and_place_1', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right04, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('R3_move_to_pose_1', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(Door04), target=C2.exit)
                invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(Door04))
        invoke('T1_rotate_to_station_7', T1, 'rotate_to_station', angleTag=quantity(0, '°'))
        with par('edit_par_4', join='all'):
            with seq('edit_seq_7'):
                invoke('H1_carry_material_13', H1, 'carry_material', payload=payload('H1.carry_material', material=Door02, source=DoorRack.Door02, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_14', H1, 'carry_material', payload=payload('H1.carry_material', material=Left02, source=BraceRack.Left02, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_15', H1, 'carry_material', payload=payload('H1.carry_material', material=Right02, source=BraceRack.Right02, target=T1.load, grasp='grip'))
            invoke('R1_process_material_4', R1, 'process_material', payload=payload('R1.process_material', material=Door01, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_3', R2, 'process_material', payload=payload('R2.process_material', material=Left07, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_8'):
                invoke('R3_pick_and_place_2', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right10, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_1', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_2', C2, 'transport_to_position', subject_id=subject_id(Door10), target=C2.exit)
                invoke('C2_release_material_2', C2, 'release_material', subject_id=subject_id(Door10))
        invoke('T1_rotate_to_station_2', T1, 'rotate_to_station', angleTag=quantity(90, '°'))
        with par('edit_par_5', join='all'):
            with seq('edit_seq_9'):
                invoke('H1_carry_material_16', H1, 'carry_material', payload=payload('H1.carry_material', material=Door08, source=DoorRack.Door08, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_17', H1, 'carry_material', payload=payload('H1.carry_material', material=Left08, source=BraceRack.Left08, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_18', H1, 'carry_material', payload=payload('H1.carry_material', material=Right08, source=BraceRack.Right08, target=T1.load, grasp='grip'))
            invoke('R1_process_material_5', R1, 'process_material', payload=payload('R1.process_material', material=Door02, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_4', R2, 'process_material', payload=payload('R2.process_material', material=Left01, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_10'):
                invoke('R3_pick_and_place_3', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right07, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_2', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_3', C2, 'transport_to_position', subject_id=subject_id(Door07), target=C2.exit)
                invoke('C2_release_material_3', C2, 'release_material', subject_id=subject_id(Door07))
        invoke('T1_rotate_to_station_9', T1, 'rotate_to_station', angleTag=quantity(180, '°'))
        with par('edit_par_6', join='all'):
            with seq('edit_seq_11'):
                invoke('H1_carry_material_19', H1, 'carry_material', payload=payload('H1.carry_material', material=Door06, source=DoorRack.Door06, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_20', H1, 'carry_material', payload=payload('H1.carry_material', material=Left06, source=BraceRack.Left06, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_21', H1, 'carry_material', payload=payload('H1.carry_material', material=Right06, source=BraceRack.Right06, target=T1.load, grasp='grip'))
            invoke('R1_process_material_6', R1, 'process_material', payload=payload('R1.process_material', material=Door08, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_5', R2, 'process_material', payload=payload('R2.process_material', material=Left02, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_12'):
                invoke('R3_pick_and_place_4', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right01, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_3', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_4', C2, 'transport_to_position', subject_id=subject_id(Door01), target=C2.exit)
                invoke('C2_release_material_4', C2, 'release_material', subject_id=subject_id(Door01))
        invoke('T1_rotate_to_station_5', T1, 'rotate_to_station', angleTag=quantity(270, '°'))
        with par('edit_par_7', join='all'):
            with seq('edit_seq_13'):
                invoke('H1_carry_material_22', H1, 'carry_material', payload=payload('H1.carry_material', material=Door03, source=DoorRack.Door03, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_23', H1, 'carry_material', payload=payload('H1.carry_material', material=Left03, source=BraceRack.Left03, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_24', H1, 'carry_material', payload=payload('H1.carry_material', material=Right03, source=BraceRack.Right03, target=T1.load, grasp='grip'))
            invoke('R1_process_material_7', R1, 'process_material', payload=payload('R1.process_material', material=Door06, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_6', R2, 'process_material', payload=payload('R2.process_material', material=Left08, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_14'):
                invoke('R3_pick_and_place_5', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right02, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_4', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_5', C2, 'transport_to_position', subject_id=subject_id(Door02), target=C2.exit)
                invoke('C2_release_material_5', C2, 'release_material', subject_id=subject_id(Door02))
        invoke('T1_rotate_to_station_11', T1, 'rotate_to_station', angleTag=quantity(0, '°'))
        with par('edit_par_8', join='all'):
            with seq('edit_seq_15'):
                invoke('H1_carry_material_25', H1, 'carry_material', payload=payload('H1.carry_material', material=Door09, source=DoorRack.Door09, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_26', H1, 'carry_material', payload=payload('H1.carry_material', material=Left09, source=BraceRack.Left09, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_27', H1, 'carry_material', payload=payload('H1.carry_material', material=Right09, source=BraceRack.Right09, target=T1.load, grasp='grip'))
            invoke('R1_process_material_8', R1, 'process_material', payload=payload('R1.process_material', material=Door03, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_7', R2, 'process_material', payload=payload('R2.process_material', material=Left06, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_16'):
                invoke('R3_pick_and_place_6', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right08, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_5', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_6', C2, 'transport_to_position', subject_id=subject_id(Door08), target=C2.exit)
                invoke('C2_release_material_6', C2, 'release_material', subject_id=subject_id(Door08))
        invoke('T1_rotate_to_station_3', T1, 'rotate_to_station', angleTag=quantity(90, '°'))
        with par('edit_par_9', join='all'):
            with seq('edit_seq_17'):
                invoke('H1_carry_material_28', H1, 'carry_material', payload=payload('H1.carry_material', material=Door05, source=DoorRack.Door05, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_29', H1, 'carry_material', payload=payload('H1.carry_material', material=Left05, source=BraceRack.Left05, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_30', H1, 'carry_material', payload=payload('H1.carry_material', material=Right05, source=BraceRack.Right05, target=T1.load, grasp='grip'))
            invoke('R1_process_material_9', R1, 'process_material', payload=payload('R1.process_material', material=Door09, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_8', R2, 'process_material', payload=payload('R2.process_material', material=Left03, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_18'):
                invoke('R3_pick_and_place_7', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right06, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_6', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_7', C2, 'transport_to_position', subject_id=subject_id(Door06), target=C2.exit)
                invoke('C2_release_material_7', C2, 'release_material', subject_id=subject_id(Door06))
        invoke('T1_rotate_to_station_10', T1, 'rotate_to_station', angleTag=quantity(180, '°'))
        with par('edit_par_10', join='all'):
            invoke('R1_process_material_10', R1, 'process_material', payload=payload('R1.process_material', material=Door05, station=T1.first, tool='torch', process='work'))
            invoke('R2_process_material_9', R2, 'process_material', payload=payload('R2.process_material', material=Left09, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_19'):
                invoke('R3_pick_and_place_8', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right03, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_7', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_8', C2, 'transport_to_position', subject_id=subject_id(Door03), target=C2.exit)
                invoke('C2_release_material_8', C2, 'release_material', subject_id=subject_id(Door03))
        invoke('T1_rotate_to_station_6', T1, 'rotate_to_station', angleTag=quantity(270, '°'))
        with par('edit_par_11', join='all'):
            invoke('R2_process_material_10', R2, 'process_material', payload=payload('R2.process_material', material=Left05, station=T1.second, tool='torch', process='work'))
            with seq('edit_seq_20'):
                invoke('R3_pick_and_place_9', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right09, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('edit_required_8', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C2_transport_to_position_9', C2, 'transport_to_position', subject_id=subject_id(Door09), target=C2.exit)
                invoke('C2_release_material_9', C2, 'release_material', subject_id=subject_id(Door09))
        invoke('T1_rotate_to_station_12', T1, 'rotate_to_station', angleTag=quantity(0, '°'))
        with seq('edit_seq_2'):
            invoke('R3_pick_and_place_10', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right05, source=T1.unload, target=C1.place, grasp='grip'))
            invoke('edit_required_9', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
            invoke('C2_transport_to_position_10', C2, 'transport_to_position', subject_id=subject_id(Door05), target=C2.exit)
            invoke('C2_release_material_10', C2, 'release_material', subject_id=subject_id(Door05))
