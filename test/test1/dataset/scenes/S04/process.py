# 满盘依次经过三个工位。每个阶段逐件交付后，再将托盘送往下一站。
with process('S04', version='ac-declarative/0.4', devices='./device',
             task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with repeat('pallet_cycles', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('unload_pallet'):
            invoke('index_to_upper', C5, 'transport_to_position',
                   subject_id=subject_id(pallet.id), target=C5.station1)
            with repeat('upper_items', over=select(pallet.items, category='A'),
                        bind='item', limit=task.max_items_per_pallet):
                with seq('unload_upper'):
                    invoke('pick_upper', R1, 'pick_and_place',
                           payload=payload('R1.pick_and_place', material=item.material,
                                           source=item.source, target=S1A.place))
                    invoke('retreat_upper', R1, 'move_to_pose',
                           payload=payload('R1.move_to_pose', target=R1.home))
                    invoke('transport_upper', S1B, 'transport_to_exit', subject_id=subject_id(item.material))
                    invoke('deliver_upper', S1B, 'release_material', subject_id=subject_id(item.material))
            invoke('index_to_cover', C5, 'transport_to_position',
                   subject_id=subject_id(pallet.id), target=C5.station2)
            with repeat('cover_items', over=select(pallet.items, category='cover'),
                        bind='item', limit=task.max_items_per_pallet):
                with seq('unload_cover'):
                    invoke('pick_cover', R2, 'pick_and_place',
                           payload=payload('R2.pick_and_place', material=item.material,
                                           source=item.source, target=S2A.place))
                    invoke('retreat_cover', R2, 'move_to_pose',
                           payload=payload('R2.move_to_pose', target=R2.home))
                    invoke('transport_cover', S2B, 'transport_to_exit', subject_id=subject_id(item.material))
                    invoke('deliver_cover', S2B, 'release_material', subject_id=subject_id(item.material))
            invoke('index_to_lower', C5, 'transport_to_position',
                   subject_id=subject_id(pallet.id), target=C5.station3)
            with repeat('lower_items', over=select(pallet.items, category='B'),
                        bind='item', limit=task.max_items_per_pallet):
                with seq('unload_lower'):
                    invoke('pick_lower', R3, 'pick_and_place',
                           payload=payload('R3.pick_and_place', material=item.material,
                                           source=item.source, target=S3A.place))
                    invoke('retreat_lower', R3, 'move_to_pose',
                           payload=payload('R3.move_to_pose', target=R3.home))
                    invoke('transport_lower', S3B, 'transport_to_exit', subject_id=subject_id(item.material))
                    invoke('deliver_lower', S3B, 'release_material', subject_id=subject_id(item.material))
            invoke('empty_pallet_to_exit', C5, 'transport_to_position',
                   subject_id=subject_id(pallet.id), target=C5.exit)
