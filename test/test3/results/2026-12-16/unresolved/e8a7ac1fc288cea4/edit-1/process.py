with process('S07', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1, per_carrier={'block': 9}), goal='./task-spec.json'):
    with seq('main_process'):
        with repeat('s2_loop_items', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
            with seq('s2_item_seq'):
                with seq('s2_transport_block'):
                    invoke('s2_c2_in', C2, 'transport_to_position', subject_id=subject_id(item.material), target='C2.pick')
                invoke('s2_r1_pick_place', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='C2.pick', target=item.target))
        with seq('s3_deliver'):
            invoke('s3_c3_out', C3, 'transport_to_position', subject_id=subject_id(job.material), target=C3.exit)
            invoke('s3_deliver', C3, 'release_material', subject_id=subject_id(job.material))
