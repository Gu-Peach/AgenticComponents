with process('S12', version='ac-declarative/0.4', devices='./device', task=production(jobs=[{'material': 'Spacer01', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer01', 'Disc': 'Disc01', 'Wheel': 'Wheel01', 'Gear': 'Gear01'}}, {'material': 'Disc01', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel01', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear01', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer02', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer02', 'Disc': 'Disc02', 'Wheel': 'Wheel02', 'Gear': 'Gear02'}}, {'material': 'Disc02', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel02', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear02', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer03', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer03', 'Disc': 'Disc03', 'Wheel': 'Wheel03', 'Gear': 'Gear03'}}, {'material': 'Disc03', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel03', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear03', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer04', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer04', 'Disc': 'Disc04', 'Wheel': 'Wheel04', 'Gear': 'Gear04'}}, {'material': 'Disc04', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel04', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear04', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}, {'material': 'Spacer05', 'input': 'F1.out', 'target': 'C5.exit', 'prototype': 'Spacer', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer05', 'Disc': 'Disc05', 'Wheel': 'Wheel05', 'Gear': 'Gear05'}}, {'material': 'Disc05', 'input': 'F2.out', 'target': 'T1.load', 'prototype': 'Disc', 'lane': 'Disc'}, {'material': 'Wheel05', 'input': 'F3.out', 'target': 'T1.wheel', 'prototype': 'Wheel', 'lane': 'Wheel'}, {'material': 'Gear05', 'input': 'F4.out', 'target': 'T1.gear', 'prototype': 'Gear', 'lane': 'Gear'}], pallets=[]), goal='./task-spec.json'):
    with seq('main'):
        with par('feed_all', join='all'):
            with seq('feed_s1'):
                invoke('f1_src', F1, 'present_material')
                invoke('c1_in', C1, 'transport_to_position', subject_id=subject_id(job.material), target='C1.entry')
                invoke('c1_pick', C1, 'transport_to_position', subject_id=subject_id(job.material), target='C1.pick')
            with seq('feed_s2'):
                invoke('f2_src', F2, 'present_material')
                invoke('c2_in', C2, 'transport_to_position', subject_id=subject_id(job.material), target='C2.entry')
                invoke('c2_pick', C2, 'transport_to_position', subject_id=subject_id(job.material), target='C2.pick')
            with seq('feed_s3'):
                invoke('f3_src', F3, 'present_material')
                invoke('c3_in', C3, 'transport_to_position', subject_id=subject_id(job.material), target='C3.entry')
                invoke('c3_pick', C3, 'transport_to_position', subject_id=subject_id(job.material), target='C3.pick')
            with seq('feed_s4'):
                invoke('f4_src', F4, 'present_material')
                invoke('c4_in', C4, 'transport_to_position', subject_id=subject_id(job.material), target='C4.entry')
                invoke('c4_pick', C4, 'transport_to_position', subject_id=subject_id(job.material), target='C4.pick')
        with seq('process_batch'):
            invoke('s5_assemble_spacer', H1, 'carry_material', payload=payload('H1.carry_material', material=job.material, source='C1.pick', target='T1.load', grasp='grip'))
            invoke('s6_assemble_disc', H1, 'carry_material', payload=payload('H1.carry_material', material=job.material, source='C2.pick', target='T1.load', grasp='grip'))
            invoke('s7_index_1', T1, 'rotate_to_station', angleTag=72)
            invoke('s8_assemble_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=job.material, source='C3.pick', target='T1.wheel'), grasp='grip')
            invoke('s9_index_2', T1, 'rotate_to_station', angleTag=144)
            invoke('s10_assemble_gear', H2, 'carry_material', payload=payload('H2.carry_material', material=job.material, source='C4.pick', target='T1.gear', grasp='grip'))
            invoke('s11_index_3', T1, 'rotate_to_station', angleTag=216)
            invoke('s12_fasten', R2, 'process_material', payload=payload('R2.process_material', material=job.material, station='T1.fasten', tool='fastener', process='fastening_tool'))
            invoke('s13_index_4', T1, 'rotate_to_station', angleTag=288)
            invoke('s14_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=job.material, source='T1.unload', target='C5.place'), grasp='grip')
            invoke('s14_convey_out', C5, 'transport_to_exit', subject_id=subject_id(job.material))
            invoke('s14_deliver', C5, 'release_material', subject_id=subject_id(job.material))
