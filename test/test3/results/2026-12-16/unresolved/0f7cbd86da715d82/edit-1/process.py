with process('S05', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with seq('main_flow'):
        with repeat('s2_loop', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
            with seq('repair_sequence'):
                invoke('s2_pick', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target='MC1.work'))
                invoke('s2_proc', MC1, 'machine_material', subject_id=subject_id(item.material))
                invoke('s2_place', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='MC1.work', target=item.target))
        invoke('s3_c3_out', C3, 'transport_to_position', subject_id=subject_id(pallet.id), target=C3.exit)
        invoke('s3_deliver', C3, 'release_material', subject_id=subject_id(pallet.id))
