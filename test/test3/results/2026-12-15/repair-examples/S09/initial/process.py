with process('S09', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J1', 'material': 'Spacer', 'input': 'Bin1.stock', 'target': 'Bench.spacer'}, {'id': 'J2', 'material': 'Disc', 'input': 'Bin2.stock', 'target': 'Bench.disc'}, {'id': 'J3', 'material': 'Wheel', 'input': 'Feed.stock', 'target': 'C2.exit'}, {'id': 'J4', 'material': 'Gear', 'input': 'Bin3.stock', 'target': 'Bench.gear'}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        with par('par_1', join='all'):
            with seq('seq_2'):
                invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(Wheel), target=C1.pick)
            with seq('seq_3'):
                invoke('H1_carry_material_1', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer, source=Bin1.stock, target=Bench.spacer, grasp='grip'))
                invoke('H1_carry_material_2', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc, source=Bin2.stock, target=Bench.disc, grasp='grip'))
        with seq('seq_4'):
            invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel, source=C1.pick, target=Bench.wheel, grasp='grip'))
            invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        invoke('H1_carry_material_3', H1, 'carry_material', payload=payload('H1.carry_material', material=Gear, source=Bin3.stock, target=Bench.gear, grasp='grip'))
        with seq('seq_5'):
            invoke('R1_move_to_pose_2', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=Stand.coupling))
            invoke('R1_grip_1', R1, 'grip')
        invoke('R1_process_material_1', R1, 'process_material', payload=payload('R1.process_material', material=Gear, station=Bench.gear, tool='fastener', process='grip'))
        with seq('seq_6'):
            invoke('R1_release_1', R1, 'release')
            invoke('R1_move_to_pose_3', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=Stand.coupling))
        with seq('seq_7'):
            invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Gear, source=Bench.gear, target=C2.entry, grasp='grip'))
            invoke('R1_move_to_pose_4', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(Wheel), target=C2.exit)
