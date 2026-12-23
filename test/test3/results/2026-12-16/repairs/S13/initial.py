with process('S13', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1, per_carrier={'carton': 12}), goal='./task-spec.json'):
    with seq('seq_1'):
        with par('par_1', join='all'):
            with seq('seq_2'):
                invoke('Deck_transport_to_position_1', Deck, 'transport_to_position', subject_id=subject_id(P01), target=Deck.dock)
            with seq('seq_3'):
                invoke('L1_lift_to_level_1', L1, 'lift_to_level', move_to_level=quantity(0.9185, 'm'))
        with seq('seq_4'):
            with par('par_2', join='all'):
                with seq('seq_5'):
                    invoke('Roller_transport_to_position_1', Roller, 'transport_to_position', subject_id=subject_id(M01_01), target=Roller.col1)
                    invoke('Roller_transport_to_position_2', Roller, 'transport_to_position', subject_id=subject_id(M01_02), target=Roller.col2)
                    invoke('Roller_transport_to_position_3', Roller, 'transport_to_position', subject_id=subject_id(M01_03), target=Roller.col3)
                    invoke('Roller_transport_to_position_4', Roller, 'transport_to_position', subject_id=subject_id(M01_04), target=Roller.col4)
                with seq('seq_6'):
                    invoke('Push_move_to_position_1', Push, 'move_to_position', position_m=quantity(1.4045367941994293, 'm'))
                    invoke('Push_move_to_position_2', Push, 'move_to_position', position_m=quantity(0, 'm'))
            with par('par_3', join='all'):
                with seq('seq_7'):
                    invoke('Roller_transport_to_position_5', Roller, 'transport_to_position', subject_id=subject_id(M01_05), target=Roller.col1)
                    invoke('Roller_transport_to_position_6', Roller, 'transport_to_position', subject_id=subject_id(M01_06), target=Roller.col2)
                    invoke('Roller_transport_to_position_7', Roller, 'transport_to_position', subject_id=subject_id(M01_07), target=Roller.col3)
                    invoke('Roller_transport_to_position_8', Roller, 'transport_to_position', subject_id=subject_id(M01_08), target=Roller.col4)
                with seq('seq_8'):
                    invoke('Push_move_to_position_3', Push, 'move_to_position', position_m=quantity(1.1045367941994304, 'm'))
                    invoke('Push_move_to_position_4', Push, 'move_to_position', position_m=quantity(0, 'm'))
            with par('par_4', join='all'):
                with seq('seq_9'):
                    invoke('Roller_transport_to_position_9', Roller, 'transport_to_position', subject_id=subject_id(M01_09), target=Roller.col1)
                    invoke('Roller_transport_to_position_10', Roller, 'transport_to_position', subject_id=subject_id(M01_10), target=Roller.col2)
                    invoke('Roller_transport_to_position_11', Roller, 'transport_to_position', subject_id=subject_id(M01_11), target=Roller.col3)
                    invoke('Roller_transport_to_position_12', Roller, 'transport_to_position', subject_id=subject_id(M01_12), target=Roller.col4)
                with seq('seq_10'):
                    invoke('Push_move_to_position_5', Push, 'move_to_position', position_m=quantity(0.8045367941994315, 'm'))
                    invoke('Push_move_to_position_6', Push, 'move_to_position', position_m=quantity(0, 'm'))
        invoke('L1_lift_to_level_2', L1, 'lift_to_level', move_to_level=quantity(1.112, 'm'))
        with seq('seq_11'):
            invoke('Deck_transport_to_position_2', Deck, 'transport_to_position', subject_id=subject_id(P01), target=Deck.exit)
            invoke('Deck_release_material_1', Deck, 'release_material', subject_id=subject_id(P01))
