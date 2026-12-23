with process('S15', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'material': 'Shell', 'input': 'C1.entry', 'target': 'C2.exit'}, {'material': 'Roof', 'input': 'Rack.pick', 'target': 'C2.dock'}], pallets=[]), goal='./task-spec.json'):
    with seq('root'):
        invoke('s1_c2_pos', C2, 'transport_to_position', subject_id=subject_id(Shell), target='C2.dock')
        with seq('s2_branch'):
            invoke('s2_r1_assemble', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Roof, source='Rack.pick', target='C2.dock', grasp='grip'))
            invoke('repair_invoke', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        with par('s2_s3_s4_parallel', join='all'):
            with seq('s3_branch'):
                invoke('s3_r2_weld', R2, 'process_material', payload=payload('R2.process_material', material=Roof, station='C2.dock', tool='electrode', process='infeed_seam'))
            with seq('s4_branch'):
                invoke('s4_r3_weld', R3, 'process_material', payload=payload('R3.process_material', material=Roof, station='C2.dock', tool='electrode', process='outfeed_seam'))
        invoke('s5_c2_exit', C2, 'transport_to_position', subject_id=subject_id(Shell), target=C2.exit)
        invoke('s5_c2_release', C2, 'release_material', subject_id=subject_id(Shell))
