# 供料与两台车床并行。共用机械臂按来料顺序装机，已完工件优先卸料。
with process('S14', version='ac-declarative/0.4', devices='./device', task=production(jobs=[
    {'id': 'J1', 'material': 'M01', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'},
    {'id': 'J2', 'material': 'M02', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'},
    {'id': 'J3', 'material': 'M03', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'},
    {'id': 'J4', 'material': 'M04', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'},
    {'id': 'J5', 'material': 'M05', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC2', 'station': 'MC2.chuck'},
    {'id': 'J6', 'material': 'M06', 'prototype': 'Blank', 'input': 'C1.entry', 'target': 'C2.exit', 'machine': 'MC1', 'station': 'MC1.chuck'},
], pallets=[]), goal='./task-spec.json'):
    with seq('tend_batch'):
        with par('feed_and_tend', join='all'):
            with repeat('feed_blanks', over=task.jobs, bind='job', limit=task.job_count):
                invoke('present_blank', C1, 'transport_to_position', subject_id=subject_id(job.material), target=C1.pick)
            with repeat('jobs_MC2', over=select(task.jobs, machine='MC2'), bind='job', limit=task.job_count):
                with seq('cycle_MC2'):
                    invoke('load_MC2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=C1.pick, target=job.station, grasp='grip'))
                    invoke('machine_MC2', MC2, 'machine_material', subject_id=subject_id(job.material))
                    invoke('unload_MC2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=job.station, target=C2.place, grasp='grip'))
                    invoke('convey_MC2', C2, 'transport_to_position', subject_id=subject_id(job.material), target=C2.exit)
                    invoke('deliver_MC2', C2, 'release_material', subject_id=subject_id(job.material))
            with repeat('jobs_MC1', over=select(task.jobs, machine='MC1'), bind='job', limit=task.job_count):
                with seq('cycle_MC1'):
                    invoke('load_MC1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=C1.pick, target=job.station, grasp='grip'))
                    invoke('machine_MC1', MC1, 'machine_material', subject_id=subject_id(job.material))
                    invoke('unload_MC1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source=job.station, target=C2.place, grasp='grip'))
                    invoke('convey_MC1', C2, 'transport_to_position', subject_id=subject_id(job.material), target=C2.exit)
                    invoke('deliver_MC1', C2, 'release_material', subject_id=subject_id(job.material))
        invoke('park_arm', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
