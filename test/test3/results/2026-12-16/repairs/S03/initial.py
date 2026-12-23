with process('S03', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J01', 'material': 'M01', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}, {'id': 'J02', 'material': 'M02', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}, {'id': 'J03', 'material': 'M03', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}, {'id': 'J04', 'material': 'M04', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}], pallets=[]), goal='./task-spec.json'):
    with seq('main'):
        with repeat('loop_jobs', over=task.jobs, bind='job', limit=task.job_count):
            with seq('process_job'):
                invoke('s1_feed', S, 'present_material')
                invoke('s1_convey_in', C1, 'transport_to_position', subject_id=subject_id(job.material), target='C1.exit')
                invoke('s2_stop_c1', C1, 'stop_conveying')
                invoke('s2_handoff', R1, 'pick_and_handoff', payload=payload('R1.pick_and_handoff', material=job.material, source='C1.exit', target='R1.handoff', receiver=R2, giver_grasp='head', receiver_grasp='tail'))
                invoke('s2_r1_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target='R1.home'))
                invoke('s2_place', R2, 'place_held_material', payload=payload('R2.place_held_material', material=job.material, target='C2.entry', grasp='tail'))
                invoke('s2_r2_home', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target='R2.home'))
                invoke('s3_convey_out', C2, 'transport_to_position', subject_id=subject_id(job.material), target='C2.exit')
                invoke('s3_release', C2, 'release_material', subject_id=subject_id(job.material))
                invoke('s3_stop_c2', C2, 'stop_conveying')
