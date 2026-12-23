with process('S12', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'material': 'Spacer01', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer01', 'Disc': 'Disc01', 'Wheel': 'Wheel01', 'Gear': 'Gear01'}}, {'material': 'Disc01', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel01', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear01', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer02', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer02', 'Disc': 'Disc02', 'Wheel': 'Wheel02', 'Gear': 'Gear02'}}, {'material': 'Disc02', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel02', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear02', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer03', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer03', 'Disc': 'Disc03', 'Wheel': 'Wheel03', 'Gear': 'Gear03'}}, {'material': 'Disc03', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel03', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear03', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer04', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer04', 'Disc': 'Disc04', 'Wheel': 'Wheel04', 'Gear': 'Gear04'}}, {'material': 'Disc04', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel04', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear04', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer05', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer05', 'Disc': 'Disc05', 'Wheel': 'Wheel05', 'Gear': 'Gear05'}}, {'material': 'Disc05', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel05', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear05', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        with par('par_1', join='all'):
            invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(Spacer01), target=C1.pick)
            invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(Disc01), target=C2.pick)
            invoke('C3_transport_to_position_1', C3, 'transport_to_position', subject_id=subject_id(Wheel01), target=C3.pick)
            invoke('C4_transport_to_position_1', C4, 'transport_to_position', subject_id=subject_id(Gear01), target=C4.pick)
        with seq('seq_2'):
            invoke('H1_carry_material_1', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer01, source=C1.pick, target=T1.load, grasp='grip'))
            invoke('H1_carry_material_2', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc01, source=C2.pick, target=T1.load, grasp='grip'))
        with par('par_2', join='all'):
            invoke('C1_transport_to_position_2', C1, 'transport_to_position', subject_id=subject_id(Spacer02), target=C1.pick)
            invoke('C2_transport_to_position_2', C2, 'transport_to_position', subject_id=subject_id(Disc02), target=C2.pick)
            invoke('T1_rotate_to_station_1', T1, 'rotate_to_station', angleTag=quantity(72, '°'))
        with par('par_3', join='all'):
            with seq('seq_3'):
                invoke('H1_carry_material_3', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer02, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_4', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc02, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('seq_4'):
                invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel01, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        with par('par_4', join='all'):
            invoke('C1_transport_to_position_3', C1, 'transport_to_position', subject_id=subject_id(Spacer03), target=C1.pick)
            invoke('C2_transport_to_position_3', C2, 'transport_to_position', subject_id=subject_id(Disc03), target=C2.pick)
            invoke('C3_transport_to_position_2', C3, 'transport_to_position', subject_id=subject_id(Wheel02), target=C3.pick)
            invoke('T1_rotate_to_station_2', T1, 'rotate_to_station', angleTag=quantity(144, '°'))
        with par('par_5', join='all'):
            with seq('seq_5'):
                invoke('H1_carry_material_5', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer03, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_6', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc03, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('seq_6'):
                invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel02, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('R1_move_to_pose_2', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('H2_carry_material_1', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear01, source=C4.pick, target=T1.gear, grasp='grip'))
        with par('par_6', join='all'):
            invoke('C1_transport_to_position_4', C1, 'transport_to_position', subject_id=subject_id(Spacer04), target=C1.pick)
            invoke('C2_transport_to_position_4', C2, 'transport_to_position', subject_id=subject_id(Disc04), target=C2.pick)
            invoke('C3_transport_to_position_3', C3, 'transport_to_position', subject_id=subject_id(Wheel03), target=C3.pick)
            invoke('C4_transport_to_position_2', C4, 'transport_to_position', subject_id=subject_id(Gear02), target=C4.pick)
            invoke('T1_rotate_to_station_3', T1, 'rotate_to_station', angleTag=quantity(216, '°'))
        with par('par_7', join='all'):
            with seq('seq_7'):
                invoke('H1_carry_material_7', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer04, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_8', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc04, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('seq_8'):
                invoke('R1_pick_and_place_3', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel03, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('R1_move_to_pose_3', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('H2_carry_material_2', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear02, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('R2_process_material_1', R2, 'process_material', payload=payload('R2.process_material', material=Gear01, station=T1.fasten, tool='fastener', process='grip'))
        with par('par_8', join='all'):
            invoke('C1_transport_to_position_5', C1, 'transport_to_position', subject_id=subject_id(Spacer05), target=C1.pick)
            invoke('C2_transport_to_position_5', C2, 'transport_to_position', subject_id=subject_id(Disc05), target=C2.pick)
            invoke('C3_transport_to_position_4', C3, 'transport_to_position', subject_id=subject_id(Wheel04), target=C3.pick)
            invoke('C4_transport_to_position_3', C4, 'transport_to_position', subject_id=subject_id(Gear03), target=C4.pick)
            invoke('T1_rotate_to_station_4', T1, 'rotate_to_station', angleTag=quantity(288, '°'))
        with par('par_9', join='all'):
            with seq('seq_9'):
                invoke('H1_carry_material_9', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer05, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('H1_carry_material_10', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc05, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('seq_10'):
                invoke('R1_pick_and_place_4', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel04, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('R1_move_to_pose_4', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('H2_carry_material_3', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear03, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('R2_process_material_2', R2, 'process_material', payload=payload('R2.process_material', material=Gear02, station=T1.fasten, tool='fastener', process='grip'))
            with seq('seq_11'):
                invoke('R3_pick_and_place_1', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear01, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('R3_move_to_pose_1', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C5_transport_to_position_1', C5, 'transport_to_position', subject_id=subject_id(Spacer01), target=C5.exit)
                invoke('C5_release_material_1', C5, 'release_material', subject_id=subject_id(Spacer01))
        with par('par_10', join='all'):
            invoke('C3_transport_to_position_5', C3, 'transport_to_position', subject_id=subject_id(Wheel05), target=C3.pick)
            invoke('C4_transport_to_position_4', C4, 'transport_to_position', subject_id=subject_id(Gear04), target=C4.pick)
            invoke('T1_rotate_to_station_5', T1, 'rotate_to_station', angleTag=quantity(0, '°'))
        with par('par_11', join='all'):
            with seq('seq_12'):
                invoke('R1_pick_and_place_5', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel05, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('R1_move_to_pose_5', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('H2_carry_material_4', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear04, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('R2_process_material_3', R2, 'process_material', payload=payload('R2.process_material', material=Gear03, station=T1.fasten, tool='fastener', process='grip'))
            with seq('seq_13'):
                invoke('R3_pick_and_place_2', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear02, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('R3_move_to_pose_2', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C5_transport_to_position_2', C5, 'transport_to_position', subject_id=subject_id(Spacer02), target=C5.exit)
                invoke('C5_release_material_2', C5, 'release_material', subject_id=subject_id(Spacer02))
        with par('par_12', join='all'):
            invoke('C4_transport_to_position_5', C4, 'transport_to_position', subject_id=subject_id(Gear05), target=C4.pick)
            invoke('T1_rotate_to_station_6', T1, 'rotate_to_station', angleTag=quantity(72, '°'))
        with par('par_13', join='all'):
            invoke('H2_carry_material_5', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear05, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('R2_process_material_4', R2, 'process_material', payload=payload('R2.process_material', material=Gear04, station=T1.fasten, tool='fastener', process='grip'))
            with seq('seq_14'):
                invoke('R3_pick_and_place_3', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear03, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('R3_move_to_pose_3', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C5_transport_to_position_3', C5, 'transport_to_position', subject_id=subject_id(Spacer03), target=C5.exit)
                invoke('C5_release_material_3', C5, 'release_material', subject_id=subject_id(Spacer03))
        invoke('T1_rotate_to_station_7', T1, 'rotate_to_station', angleTag=quantity(144, '°'))
        with par('par_14', join='all'):
            invoke('R2_process_material_5', R2, 'process_material', payload=payload('R2.process_material', material=Gear05, station=T1.fasten, tool='fastener', process='grip'))
            with seq('seq_15'):
                invoke('R3_pick_and_place_4', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear04, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('R3_move_to_pose_4', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('C5_transport_to_position_4', C5, 'transport_to_position', subject_id=subject_id(Spacer04), target=C5.exit)
                invoke('C5_release_material_4', C5, 'release_material', subject_id=subject_id(Spacer04))
        invoke('T1_rotate_to_station_8', T1, 'rotate_to_station', angleTag=quantity(216, '°'))
        with seq('seq_16'):
            invoke('R3_pick_and_place_5', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear05, source=T1.unload, target=C5.place, grasp='grip'))
            invoke('R3_move_to_pose_5', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
            invoke('C5_transport_to_position_5', C5, 'transport_to_position', subject_id=subject_id(Spacer05), target=C5.exit)
            invoke('C5_release_material_5', C5, 'release_material', subject_id=subject_id(Spacer05))
