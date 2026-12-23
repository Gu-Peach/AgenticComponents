with process('S17', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'material': 'S01', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A01', 'b': 'B01', 'c': 'C01', 'input': 'Feed.entry', 'target': 'C2.exit'}, {'material': 'A01', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'B01', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'C01', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'S02', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A02', 'b': 'B02', 'c': 'C02', 'input': 'Feed.entry', 'target': 'C2.exit'}, {'material': 'A02', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'B02', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'C02', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'S03', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A03', 'b': 'B03', 'c': 'C03', 'input': 'Feed.entry', 'target': 'C2.exit'}, {'material': 'A03', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'B03', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'C03', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'S04', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A04', 'b': 'B04', 'c': 'C04', 'input': 'Feed.entry', 'target': 'C2.exit'}, {'material': 'A04', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'B04', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'C04', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'S05', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A05', 'b': 'B05', 'c': 'C05', 'input': 'Feed.entry', 'target': 'C2.exit'}, {'material': 'A05', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'B05', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}, {'material': 'C05', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=select(task.jobs, kind='sheet'), bind='job', limit=task.job_count):
            with seq('seq_2'):
                with seq('seq_3'):
                    invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(job.material), target=C1.pick)
                    invoke('Lift_accept_material_1', Lift, 'accept_material', payload=payload('Lift.accept_material', material=job.material, source=C1.pick))
                    invoke('Rail_move_to_location_1', Rail, 'move_to_location', target=Rail.table)
                    invoke('Lift_release_material_1', Lift, 'release_material', payload=payload('Lift.release_material', material=job.material, target=C3.sort))
                with seq('seq_4'):
                    invoke('C3_transport_to_position_1', C3, 'transport_to_position', subject_id=subject_id(job.material), target=C3.cut)
                    invoke('Laser_machine_material_1', Laser, 'machine_material', subject_id=subject_id(job.material))
                    invoke('C3_transport_to_position_2', C3, 'transport_to_position', subject_id=subject_id(job.material), target=C3.sort)
                with par('par_1', join='all'):
                    with seq('seq_5'):
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.a, source=C3.sort, target=BinC.load, grasp='grip'))
                        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                    with seq('seq_6'):
                        invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.b, source=C3.sort, target=BinA.load, grasp='grip'))
                        invoke('R1_move_to_pose_2', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                    with seq('seq_7'):
                        invoke('R1_pick_and_place_3', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.c, source=C3.sort, target=BinB.load, grasp='grip'))
                        invoke('R1_move_to_pose_3', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                with seq('seq_8'):
                    invoke('Lift_accept_material_2', Lift, 'accept_material', payload=payload('Lift.accept_material', material=job.material, source=C3.sort))
                    invoke('Rail_move_to_location_2', Rail, 'move_to_location', target=Rail.waste)
                    invoke('Lift_release_material_2', Lift, 'release_material', payload=payload('Lift.release_material', material=job.material, target=C2.drop))
                    invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(job.material), target=C2.exit)
                    invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(job.material))
        with par('par_2', join='all'):
            with seq('seq_9'):
                invoke('AGV_transport_group_1', AGV, 'transport_group', source=BinC.pickup, target=AGV.unload, group='GA')
                invoke('C4_transport_to_position_1', C4, 'transport_to_position', subject_id=subject_id(A01), target=C4.exit)
                invoke('C4_release_material_1', C4, 'release_material', subject_id=subject_id(A01))
            with seq('seq_10'):
                invoke('AGV_transport_group_2', AGV, 'transport_group', source=BinA.pickup, target=AGV.unload, group='GB')
                invoke('C4_transport_to_position_2', C4, 'transport_to_position', subject_id=subject_id(B01), target=C4.exit)
                invoke('C4_release_material_2', C4, 'release_material', subject_id=subject_id(B01))
            with seq('seq_11'):
                invoke('AGV_transport_group_3', AGV, 'transport_group', source=BinB.pickup, target=AGV.unload, group='GC')
                invoke('C4_transport_to_position_3', C4, 'transport_to_position', subject_id=subject_id(C01), target=C4.exit)
                invoke('C4_release_material_3', C4, 'release_material', subject_id=subject_id(C01))
