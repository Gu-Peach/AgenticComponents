with process('S05', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
            with seq('seq_2'):
                invoke('F1_present_material_1', F1, 'present_material')
                invoke('C1_transport_to_position_1', C1, 'transport_to_position', subject_id=subject_id(pallet.id), target='C1.belt')
                invoke('C1_transport_to_exit_1', C1, 'transport_to_exit', subject_id=subject_id(pallet.id))
                invoke('C1_release_material_1', C1, 'release_material', subject_id=subject_id(pallet.id))
                invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target='C2.belt')
                invoke('C2_transport_to_position_2', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target='C3.station')
                with repeat('repeat_2', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_3'):
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target='MC1.work'))
                        invoke('MC1_machine_material_1', MC1, 'machine_material', subject_id=subject_id(item.material))
                        invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='MC1.work', target=item.target))
                invoke('C2_transport_to_exit_1', C2, 'transport_to_exit', subject_id=subject_id(pallet.id))
                invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(pallet.id))
                invoke('C3_transport_to_exit_1', C3, 'transport_to_exit', subject_id=subject_id(pallet.id))
                invoke('C3_release_material_1', C3, 'release_material', subject_id=subject_id(pallet.id))
