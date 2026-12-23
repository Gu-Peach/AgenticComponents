with process('S08', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J01', 'material': 'M01', 'prototype': 'Workpiece', 'input': 'F1.work', 'target': 'F1.work'}, {'id': 'J02', 'material': 'M02', 'prototype': 'Workpiece', 'input': 'F1.work', 'target': 'F1.work'}, {'id': 'J03', 'material': 'M03', 'prototype': 'Workpiece', 'input': 'F1.work', 'target': 'F1.work'}, {'id': 'J04', 'material': 'M04', 'prototype': 'Workpiece', 'input': 'F1.work', 'target': 'F1.work'}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.jobs, bind='job', limit=task.job_count):
            with seq('seq_2'):
                invoke('F1_present_material_1', F1, 'present_material')
                invoke('H1_carry_material_1', H1, 'carry_material', payload=payload('H1.carry_material', grasp='grip', material=job.material, source=F1.work, target=T1.slot1))
                invoke('T1_rotate_to_station_1', T1, 'rotate_to_station', angleTag=quantity(180, '°'))
                invoke('R1_process_material_1', R1, 'process_material', payload=payload('R1.process_material', material=job.material, process=Workpiece.weld, station=T1.index2, tool=R1.torch))
                invoke('T1_rotate_to_station_2', T1, 'rotate_to_station', angleTag=0)
                invoke('H1_carry_material_2', H1, 'carry_material', payload=payload('H1.carry_material', grasp='grip', material=job.material, source=T1.slot1, target=F1.work))
