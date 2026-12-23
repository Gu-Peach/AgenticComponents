# 托盘停靠、调平与首组进料并行；每排先集齐四件，再横推、回程。
with process('S13', version='ac-declarative/0.4', devices='./device',
             task=production(carrier_template='Pallet', count=1, per_carrier={'carton':12}), goal='./task-spec.json'):
    with seq('row_loading'):
        with par('concurrent_infeed', join='all'):
            with seq('dock_and_level'):
                invoke('dock', Deck, 'transport_to_position', subject_id=subject_id(P01), target=Deck.dock)
                invoke('level_deck', L1, 'lift_to_level', move_to_level=quantity(0.9185, 'm'))
            with seq('stage_row_1'):
                invoke('stage_M01_01', Roller, 'transport_to_position', subject_id=subject_id(M01_01), target=Roller.col1)
                invoke('stage_M01_02', Roller, 'transport_to_position', subject_id=subject_id(M01_02), target=Roller.col2)
                invoke('stage_M01_03', Roller, 'transport_to_position', subject_id=subject_id(M01_03), target=Roller.col3)
                invoke('stage_M01_04', Roller, 'transport_to_position', subject_id=subject_id(M01_04), target=Roller.col4)
        invoke('push_row_1', Push, 'move_to_position', position_m=quantity(1.4045368, 'm'))
        invoke('retract_1', Push, 'move_to_position', position_m=quantity(0, 'm'))
        with seq('stage_row_2'):
            invoke('stage_M01_05', Roller, 'transport_to_position', subject_id=subject_id(M01_05), target=Roller.col1)
            invoke('stage_M01_06', Roller, 'transport_to_position', subject_id=subject_id(M01_06), target=Roller.col2)
            invoke('stage_M01_07', Roller, 'transport_to_position', subject_id=subject_id(M01_07), target=Roller.col3)
            invoke('stage_M01_08', Roller, 'transport_to_position', subject_id=subject_id(M01_08), target=Roller.col4)
        invoke('push_row_2', Push, 'move_to_position', position_m=quantity(1.1045368, 'm'))
        invoke('retract_2', Push, 'move_to_position', position_m=quantity(0, 'm'))
        with seq('stage_row_3'):
            invoke('stage_M01_09', Roller, 'transport_to_position', subject_id=subject_id(M01_09), target=Roller.col1)
            invoke('stage_M01_10', Roller, 'transport_to_position', subject_id=subject_id(M01_10), target=Roller.col2)
            invoke('stage_M01_11', Roller, 'transport_to_position', subject_id=subject_id(M01_11), target=Roller.col3)
            invoke('stage_M01_12', Roller, 'transport_to_position', subject_id=subject_id(M01_12), target=Roller.col4)
        invoke('push_row_3', Push, 'move_to_position', position_m=quantity(0.8045368, 'm'))
        invoke('retract_3', Push, 'move_to_position', position_m=quantity(0, 'm'))
        invoke('raise_loaded_deck', L1, 'lift_to_level', move_to_level=quantity(1.112, 'm'))
        invoke('convey_full_pallet', Deck, 'transport_to_position', subject_id=subject_id(P01), target=Deck.exit)
        invoke('release_full_pallet', Deck, 'release_material', subject_id=subject_id(P01))
