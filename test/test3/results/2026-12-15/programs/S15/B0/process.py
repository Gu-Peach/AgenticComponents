with process('S15', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'material': 'Shell', 'input': 'C1.entry', 'target': 'C2.exit'}, {'material': 'Roof', 'input': 'Rack.pick', 'target': 'C2.dock'}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(Shell), target=C2.dock)
        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Roof, source=Rack.pick, target=C2.dock, grasp='grip'))
        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        with par('par_1', join='all'):
            invoke('R2_process_material_1', R2, 'process_material', payload=payload('R2.process_material', material=Roof, station=C2.dock, tool='electrode', process='infeed_seam'))
            invoke('R3_process_material_1', R3, 'process_material', payload=payload('R3.process_material', material=Roof, station=C2.dock, tool='electrode', process='outfeed_seam'))
        invoke('C2_transport_to_position_2', C2, 'transport_to_position', subject_id=subject_id(Shell), target=C2.exit)
        invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(Shell))
