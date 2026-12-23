with process('S18', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=4, per_carrier={'box': 6}), goal='./task-spec.json'):
    with seq('main'):
        with par('process_lanes', join='all'):
            with repeat('loop_lane1', over=select(task.pallets, id='P01'), bind='pallet', limit=task.pallet_count):
                with seq('lane1_seq'):
                    invoke('l1_infeed', Infeed, 'transport_to_position', subject_id=subject_id(pallet.id), target='Infeed.source')
                    invoke('l1_transfer_near', Transfer, 'move_to_location', target='Transfer.near')
                    invoke('l1_lane_entry', Lane1In, 'release_material', subject_id=pallet.id)
                    invoke('l1_load_pos', Lane1, 'transport_to_position', subject_id=subject_id(pallet.id), target='Lane1.load')
                    with repeat('loop_items_1', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                        with seq('box_flow_1'):
                            invoke('belt_feed', Belt, 'transport_to_position', subject_id=subject_id(item.material), target='Belt.near')
                            invoke('r1_pick', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source='Belt.near', target='Lane1.load', grasp='grip'))
                    invoke('l1_exit', Lane1, 'transport_to_exit', subject_id=pallet.id)
                    invoke('l1_out', Lane1Out, 'transport_to_position', subject_id=pallet.id, target='Lane1.merge')
                    invoke('ret_near', Return, 'move_to_location', target='Return.near')
                    invoke('ramp_out', Ramp, 'release_material', subject_id=pallet.id)
                    invoke('bend_out', Bend, 'release_material', subject_id=pallet.id)
                    invoke('entry_end_out', EntryEnd, 'release_material', subject_id=pallet.id)
                    invoke('rollers_out', Rollers, 'release_material', subject_id=pallet.id)
                    invoke('end_park_1', End, 'transport_to_position', subject_id=subject_id(pallet.id), target='End.park04')
            with repeat('loop_lane2', over=select(task.pallets, id='P02'), bind='pallet', limit=task.pallet_count):
                with seq('lane2_seq'):
                    invoke('l2_infeed', Infeed, 'transport_to_position', subject_id=subject_id(pallet.id), target='Infeed.source')
                    invoke('l2_transfer_far', Transfer, 'move_to_location', target='Transfer.far')
                    invoke('l2_lane_entry', Lane2In, 'release_material', subject_id=pallet.id)
                    invoke('l2_load_pos', Lane2, 'transport_to_position', subject_id=subject_id(pallet.id), target='Lane2.load')
                    with repeat('loop_items_2', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                        with seq('box_flow_2'):
                            invoke('belt_feed_2', Belt, 'transport_to_position', subject_id=subject_id(item.material), target='Belt.near')
                            invoke('belt_exit_2', Belt, 'release_material', subject_id=item.material)
                            invoke('r2_pick', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source='Belt.far', target='Lane2.load', grasp='grip'))
                    invoke('l2_exit', Lane2, 'transport_to_exit', subject_id=pallet.id)
                    invoke('l2_out', Lane2Out, 'transport_to_position', subject_id=pallet.id, target='Lane2.merge')
                    invoke('ret_far', Return, 'move_to_location', target='Return.far')
                    invoke('ramp_out_2', Ramp, 'release_material', subject_id=pallet.id)
                    invoke('bend_out_2', Bend, 'release_material', subject_id=pallet.id)
                    invoke('entry_end_out_2', EntryEnd, 'release_material', subject_id=pallet.id)
                    invoke('rollers_out_2', Rollers, 'release_material', subject_id=pallet.id)
                    invoke('end_park_2', End, 'transport_to_position', subject_id=subject_id(pallet.id), target='End.park03')
