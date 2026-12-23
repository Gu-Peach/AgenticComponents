with process('S06', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'id': 'J01', 'material': 'M01', 'prototype': 'Workpiece', 'input': 'C1.entry', 'slot': 'STORE.slot1', 'target': 'C2.exit', 'in_slot_position': -0.383069326, 'in_slot_height': 0.839999982, 'out_slot_position': -0.383069326, 'out_slot_height': 0.839999982}, {'id': 'J02', 'material': 'M02', 'prototype': 'Workpiece', 'input': 'C1.entry', 'slot': 'STORE.slot2', 'target': 'C2.exit', 'in_slot_position': -0.383069326, 'in_slot_height': 1.439999968, 'out_slot_position': -0.383069326, 'out_slot_height': 1.439999968}, {'id': 'J03', 'material': 'M03', 'prototype': 'Workpiece', 'input': 'C1.entry', 'slot': 'STORE.slot3', 'target': 'C2.exit', 'in_slot_position': -0.383069326, 'in_slot_height': 2.039999955, 'out_slot_position': -0.383069326, 'out_slot_height': 2.039999955}, {'id': 'J04', 'material': 'M04', 'prototype': 'Workpiece', 'input': 'C1.entry', 'slot': 'STORE.slot4', 'target': 'C2.exit', 'in_slot_position': -0.383069326, 'in_slot_height': 2.639999941, 'out_slot_position': -0.383069326, 'out_slot_height': 2.639999941}], pallets=[]), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.jobs, bind='job', limit=task.job_count):
            with seq('seq_2'):
                invoke('C1_transport_to_exit_1', C1, 'transport_to_exit', subject_id=subject_id(job.material))
                invoke('C1_stop_conveying_1', C1, 'stop_conveying')
                invoke('T1_move_to_position_1', T1, 'move_to_position', position_m=quantity(-0.017538393, 'm'))
                invoke('L1_lift_to_level_1', L1, 'lift_to_level', move_to_level=quantity(0.539999988, 'm'))
                invoke('L1_accept_material_1', L1, 'accept_material', payload=payload('L1.accept_material', material=job.material, source=C1.exit))
                invoke('T1_move_to_position_2', T1, 'move_to_position', position_m=quantity(job.in_slot_position, 'm'))
                invoke('L1_lift_to_level_2', L1, 'lift_to_level', move_to_level=quantity(job.in_slot_height, 'm'))
                invoke('L1_release_material_1', L1, 'release_material', payload=payload('L1.release_material', material=job.material, target=job.slot))
        with repeat('repeat_2', over=task.jobs, bind='job', limit=task.job_count):
            with seq('seq_3'):
                invoke('T2_move_to_position_1', T2, 'move_to_position', position_m=quantity(job.out_slot_position, 'm'))
                invoke('L2_lift_to_level_1', L2, 'lift_to_level', move_to_level=quantity(job.out_slot_height, 'm'))
                invoke('L2_accept_material_1', L2, 'accept_material', payload=payload('L2.accept_material', material=job.material, source=job.slot))
                invoke('T2_move_to_position_2', T2, 'move_to_position', position_m=quantity(-2.013683351, 'm'))
                invoke('L2_lift_to_level_2', L2, 'lift_to_level', move_to_level=quantity(0.539999988, 'm'))
                invoke('L2_release_material_1', L2, 'release_material', payload=payload('L2.release_material', material=job.material, target=C2.entry))
                invoke('C2_transport_to_exit_1', C2, 'transport_to_exit', subject_id=subject_id(job.material))
                invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(job.material))
                invoke('C2_stop_conveying_1', C2, 'stop_conveying')
