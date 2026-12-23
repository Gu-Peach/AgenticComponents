with process('S07', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1, per_carrier={'block': 9}), goal='./task-spec.json'):
    with seq('main_process'):
        invoke('s1_feed_pallet', F2, 'present_material')
        with seq('s1_transport_pallet'):
            invoke('s1_c5_in', C5, 'transport_to_position', subject_id=subject_id(job.material), target='C5.belt')
            invoke('s1_c5_out', C5, 'transport_to_exit', subject_id=subject_id(job.material))
            invoke('s1_c5_release', C5, 'release_material', subject_id=subject_id(job.material))
            invoke('s1_c4_in', C4, 'transport_to_position', subject_id=subject_id(job.material), target='C4.belt')
            invoke('s1_c4_load', C4, 'transport_to_position', subject_id=subject_id(job.material), target='C3.load')
            invoke('s1_dock', C4, 'transport_to_position', subject_id=subject_id(job.material), target='C3.load')
        with repeat('s2_loop_items', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
            with seq('s2_item_seq'):
                invoke('s2_feed_block', F1, 'present_material')
                with seq('s2_transport_block'):
                    invoke('s2_c1_in', C1, 'transport_to_position', subject_id=subject_id(item.material), target='C1.belt')
                    invoke('s2_c1_out', C1, 'transport_to_exit', subject_id=subject_id(item.material))
                    invoke('s2_c1_release', C1, 'release_material', subject_id=subject_id(item.material))
                    invoke('s2_c2_in', C2, 'transport_to_position', subject_id=subject_id(item.material), target='C2.pick')
                invoke('s2_r1_pick_place', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='C2.pick', target=item.target))
        with seq('s3_deliver'):
            invoke('s3_c4_out', C4, 'transport_to_exit', subject_id=subject_id(job.material))
            invoke('s3_c4_release', C4, 'release_material', subject_id=subject_id(job.material))
            invoke('s3_c3_out', C3, 'transport_to_exit', subject_id=subject_id(job.material))
            invoke('s3_deliver', C3, 'release_material', subject_id=subject_id(job.material))
