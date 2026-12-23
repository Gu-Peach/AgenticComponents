with process('S03', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J01', 'material': 'M01', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}, {'id': 'J02', 'material': 'M02', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}, {'id': 'J03', 'material': 'M03', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}, {'id': 'J04', 'material': 'M04', 'prototype': 'Bottle', 'input': 'C1.entry', 'target': 'C2.exit'}], pallets=[]), goal='./task-spec.json'):
    with repeat('repeat_1', over=task.jobs, bind='job', limit=task.job_count):
        with seq('seq_1'):
            invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(job.material), target=C1.exit)
            with seq('seq_2'):
                invoke('C1_stop_conveying_1', C1, 'stop_conveying')
                invoke('R1_pick_and_handoff_1', R1, 'pick_and_handoff', payload=payload('R1.pick_and_handoff', material=job.material, source=C1.exit, target=R1.handoff, receiver=R2, giver_grasp='head', receiver_grasp='tail'))
                invoke('R2_place_held_material_1', R2, 'place_held_material', payload=payload('R2.place_held_material', material=job.material, target=C2.entry, grasp='tail'))
                invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                invoke('R2_move_to_pose_1', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
            with seq('seq_3'):
                invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(job.material), target=C2.exit)
                invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(job.material))
                invoke('C2_stop_conveying_1', C2, 'stop_conveying')
