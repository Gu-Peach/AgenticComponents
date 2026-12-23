# 先定位空托盘，再循环取件；每件物料绑定到本盘唯一的目标槽位。
with process('S07', version='ac-declarative/0.4', devices='./device',
             task=production(carrier_template='Pallet', count=1, per_carrier={'block': 9}),
             goal='./task-spec.json'):
    with repeat('pallets', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('load_one_pallet'):
            invoke('dock_empty_pallet', C3, 'transport_to_position',
                   subject_id=subject_id(pallet.id), target=C3.load)
            with repeat('nine_slots', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                with seq('load_one_block'):
                    invoke('present_block', C2, 'transport_to_position',
                           subject_id=subject_id(item.material), target=C2.pick)
                    invoke('place_in_slot', R1, 'pick_and_place',
                           payload=payload('R1.pick_and_place', material=item.material,
                                           source=C2.pick, target=item.target))
                    invoke('return_home', R1, 'move_to_pose',
                           payload=payload('R1.move_to_pose', target=R1.home))
            invoke('take_full_pallet_to_exit', C3, 'transport_to_position',
                   subject_id=subject_id(pallet.id), target=C3.exit)
            invoke('release_full_pallet', C3, 'release_material', subject_id=subject_id(pallet.id))
            invoke('stop_pallet_line', C3, 'stop_conveying')
