with process('S14', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J1', 'material': 'M01', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'}, {'id': 'J2', 'material': 'M02', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'}, {'id': 'J3', 'material': 'M03', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'}, {'id': 'J4', 'material': 'M04', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'}, {'id': 'J5', 'material': 'M05', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'}, {'id': 'J6', 'material': 'M06', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        with par('par_1', join='all'):
            with repeat('repeat_1', over=select(task.jobs, machine='MC2'), bind='job', limit=task.job_count):
                with seq('seq_2'):
                    with seq('seq_3'):
                        invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(job.material), target=C1.pick)
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=C1.pick, target=job.station, grasp='grip'))
                    invoke('MC2_machine_material_1', MC2, 'machine_material', subject_id=subject_id(job.material))
                    with seq('seq_4'):
                        invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=job.station, target=C2.place, grasp='grip'))
                        invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(job.material), target=C2.exit)
                        invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(job.material))
            with repeat('repeat_2', over=select(task.jobs, machine='MC1'), bind='job', limit=task.job_count):
                with seq('seq_5'):
                    with seq('seq_6'):
                        invoke('C1_transport_to_position_2', C1, 'transport_to_position', subject_id=subject_id(job.material), target=C1.pick)
                        invoke('R1_pick_and_place_3', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=C1.pick, target=job.station, grasp='grip'))
                    invoke('MC1_machine_material_1', MC1, 'machine_material', subject_id=subject_id(job.material))
                    with seq('seq_7'):
                        invoke('R1_pick_and_place_4', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=job.station, target=C2.place, grasp='grip'))
                        invoke('C2_transport_to_position_2', C2, 'transport_to_position', subject_id=subject_id(job.material), target=C2.exit)
                        invoke('C2_release_material_2', C2, 'release_material', subject_id=subject_id(job.material))
        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
