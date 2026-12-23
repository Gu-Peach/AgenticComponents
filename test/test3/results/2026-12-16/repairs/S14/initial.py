with process('S14', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J1', 'material': 'M01', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'}, {'id': 'J2', 'material': 'M02', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'}, {'id': 'J3', 'material': 'M03', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'}, {'id': 'J4', 'material': 'M04', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'}, {'id': 'J5', 'material': 'M05', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'}, {'id': 'J6', 'material': 'M06', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'}], pallets=[]), goal='./task-spec.json'):
    with par('root', join='all'):
        with seq('feed_loop'):
            invoke('f1_present', F1, 'present_material', payload=payload('F1.present_material'))
            with repeat('l3_feed', over=L3, bind='job', limit=6):
                invoke('f1_feed', F1, 'present_material', payload=payload('F1.present_material', source=F1.surface, target=C1.entry))
                invoke('c1_convey_in', C1, 'transport_to_position', subject_id=subject_id(job.material), target='C1.pick')
        with seq('mc2_branch'):
            with repeat('l2_process', over=L2, bind='job', limit=3):
                invoke('r1_pick_mc2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source='C1.pick', target='MC2.chuck'))
                invoke('mc2_machine', MC2, 'machine_material', subject_id=subject_id(job.material))
                invoke('r1_place_out_mc2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source='MC2.chuck', target='C2.place'))
                invoke('c2_convey_out_mc2', C2, 'transport_to_exit', subject_id=subject_id(job.material))
                invoke('c2_release_mc2', C2, 'release_material', subject_id=subject_id(job.material))
        with seq('mc1_branch'):
            with repeat('l1_process', over=L1, bind='job', limit=3):
                invoke('r1_pick_mc1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source='C1.pick', target='MC1.chuck'))
                invoke('mc1_machine', MC1, 'machine_material', subject_id=subject_id(job.material))
                invoke('r1_place_out_mc1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source='MC1.chuck', target='C2.place'))
                invoke('c2_convey_out_mc1', C2, 'transport_to_exit', subject_id=subject_id(job.material))
                invoke('c2_release_mc1', C2, 'release_material', subject_id=subject_id(job.material))
        invoke('r1_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target='R1.home'))
