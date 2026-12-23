with process('S07', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1, per_carrier={'block': 9}), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
            with seq('seq_2'):
                invoke('F2_present_material_1', F2, 'present_material')
                invoke('C5_transport_to_position_1', C5, 'transport_to_position', subject_id=subject_id(pallet), target='C5.belt')
                invoke('C5_release_material_1', C5, 'release_material', subject_id=subject_id(pallet))
                invoke('C4_transport_to_position_1', C4, 'transport_to_position', subject_id=subject_id(pallet), target='C3.load')
        with repeat('repeat_2', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
            with seq('seq_3'):
                invoke('F1_present_material_1', F1, 'present_material')
                invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(item), target='C1.belt')
                invoke('C1_release_material_1', C1, 'release_material', subject_id=subject_id(item))
                invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(item), target='C2.pick')
                invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='C2.pick', target=item.target))
        with seq('seq_4'):
            invoke('C4_transport_to_exit_1', C4, 'transport_to_exit', subject_id=subject_id(pallet))
            invoke('C4_release_material_1', C4, 'release_material', subject_id=subject_id(pallet))
            invoke('C3_transport_to_exit_1', C3, 'transport_to_exit', subject_id=subject_id(pallet))
            invoke('C3_release_material_1', C3, 'release_material', subject_id=subject_id(pallet))
