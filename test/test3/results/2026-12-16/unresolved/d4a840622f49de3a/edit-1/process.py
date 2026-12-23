with process('S05', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
            with seq('seq_2'):
                with repeat('repeat_2', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_3'):
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target='MC1.work'))
                        invoke('MC1_machine_material_1', MC1, 'machine_material', subject_id=subject_id(item.material))
                        invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='MC1.work', target=item.target))
                invoke('C3_transport_to_exit_1', C3, 'transport_to_position', subject_id=subject_id(pallet.id), target=C3.exit)
                invoke('C3_release_material_1', C3, 'release_material', subject_id=subject_id(pallet.id))
