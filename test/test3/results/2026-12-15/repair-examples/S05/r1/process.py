with process('S05', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with repeat('k13', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('k30'):
            invoke('k31', C3, 'transport_to_position', subject_id=subject_id(pallet.id), target=C3.station)
            with repeat('k52', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                with seq('k90'):
                    invoke('k91', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target=MC1.work))
                    invoke('k92', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                    invoke('repair_MC1_machine_material_1', MC1, 'machine_material', subject_id=subject_id(item.material))
                    invoke('k93', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=MC1.work, target=item.source))
                    invoke('k94', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('k34', C3, 'transport_to_position', subject_id=subject_id(pallet.id), target=C3.exit)
            invoke('k35', C3, 'release_material', subject_id=subject_id(pallet.id))
            invoke('k36', C3, 'stop_conveying')
