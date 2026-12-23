with process('S05', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with seq('main_flow'):
        invoke('s1_feed', F1, 'present_material')
        invoke('s1_c1_in', C1, 'transport_to_position', subject_id=subject_id(pallet.id), target='C1.belt')
        invoke('s1_c1_out', C1, 'transport_to_exit', subject_id=subject_id(pallet.id))
        invoke('s1_seam_12', C1, 'release_material', subject_id=subject_id(pallet.id))
        invoke('s1_c2_in', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target='C2.belt')
        invoke('s1_c2_pos', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target='C3.station')
        invoke('s1_dock', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target='C3.station')
        with repeat('s2_loop', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
            invoke('s2_pick', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target='MC1.work'))
            invoke('s2_proc', MC1, 'machine_material', subject_id=subject_id(item.material))
            invoke('s2_place', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='MC1.work', target=item.target))
        invoke('s3_c2_out', C2, 'transport_to_exit', subject_id=subject_id(pallet.id))
        invoke('s3_seam_23', C2, 'release_material', subject_id=subject_id(pallet.id))
        invoke('s3_c3_out', C3, 'transport_to_exit', subject_id=subject_id(pallet.id))
        invoke('s3_deliver', C3, 'release_material', subject_id=subject_id(pallet.id))
