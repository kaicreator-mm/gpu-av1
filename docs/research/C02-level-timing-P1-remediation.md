# C02 P1-01 design remediation: defined Level 2.0 wire proof candidate
2026-11-30. Scope: design only, no AV1 candidate implemented or bitstream emitted. Prior admission #13/7279823116: G07 interim and C01 accepted, C02 HOLD_LEVEL_PROOF_P1. This proposed successor replaces only the C02 profile, timing, OBU layout, SB traversal and entropy witness method of G05C-resident-wire-contract.md. Other accepted grammar and reconstruction principles remain. Independent scoped review required before C02 implementation. C01 is not blocked.
 
## 1. Design choice and identity
Keep Main (profile0) 8bit 4:2:0 limited-range unspecified color description SDR gray sample128, positive Q128, all visible KEY frames, only NONE/skip/DC, no residual/tools. Change geometry from 64x64 to **192x256**, 3x4 full 64SB, one tile. Input count **2..4**, 30/1fps, exactly 73728 visible input bytes per frame, all128. One-frame case deferred because Annex A's temporal-unit rate uses following/previous unit and neither exists for a lone TU. 2..4 TUs allow exact time intervals. No arbitrary input or residual support. Geometry chosen to bound even the fastest resource-mode decode cadence (112.5 frames/s <150 header/s and960 tile/s), not rely on nominal display rate to bound decode activity. Select Level2.0 idx0, Main inferred tier0. Do not use idx31 or invent metadata.
 
Pinned AOM release commit 4f2ff41559ab4ac241d1957a17e1f1c2814e26d2; PDF SHA256 ec44e9fc42c4e5851faa879a1818dcb9014d834bbdd9420ccca7dcea05a3abe9. Exact normative blobs from #13: syntax 5946438981420d17655b741f5577a504558658ae; semantics 692a070d80bda24c11703b23d1d046d86ec179df; decoding f67124f65d08d8bc2e526ffd4cefa3e6a0c1fda6; parsing fc8b5bc9cec5983bdea05666795002a843130541; tables 003e53502daa0baef67a35173f0999f428a42c20; symbols 06b95db63375ece732b56120fb7056b08eb3b1f3; conventions 7b2bf95b0461df453a7fa794e6137763bccc11eb; Annex A a9ba054e92ac65b4c8dcdd5d28539064ef1d1d79; Annex E e562e8df7e4de0290df65863af17b177652d2c84. Targeted exact clause inspection, not claim complete spec review.
 
## 2. Legal frame-related size (P1a)
Use OBU_TEMPORAL_DELIMITER (empty payload) every TU, one OBU_SEQUENCE_HEADER before first frame, separate OBU_FRAME_HEADER then OBU_TILE_GROUP for each frame. Low overhead, has_size=1, extension=0, reserved bits0. No OBU_FRAME, OBU_PADDING, metadata, redundant headers or arbitrary appended tile bytes. The separate frame header is explicitly permitted by syntax 44–57,580–594 and semantics 1306–1328,2407–2412. Generic OBU parser syntax 64–70 invokes trailing_bits for FRAME_HEADER; syntax 104–111 and semantics 28–35,120–125 allow optional zero padding bytes after the required one bit. **Set FRAME_HEADER obu_size=160 bytes** (payload, excludes one-byte OBU header and two-byte LEB128 size). Exactly 42 signaled frame header bits, trailing one at bit42 and zeros at bits43..1279. This is normative header trailing padding, not added compressed syntax or tile padding. Reviewer to verify applicability and no implementation-specific restriction. Tile length is prospectively 7 bytes by section4's mathematical range derivation, not emitted data. Frame-header OBU 163 bytes, tile-group OBU 9 bytes (one header byte + one size byte +7). Annex A 173–195 CompressedSize=163+9−128=44 >0, UnCompressedSize=192*256*15/8=92160, CompressedRatio=92160/44=2094.545... >2.5. Even if actual legal tile length is 1..92 (conservative range bound), related bytes 166..257 and CompressedSize38..129, ratio >=714; however implementation must enforce the exact profile and actual verified lengths, and explain any mismatch with 7-byte prediction before release. The previous negative denominator is resolved by explicit legal frame-header trailing bits counted in a listed related OBU, not a denominator clamp or padding OBU. Sequence header and TD/IVF do not contribute to CompressedSize. No assertion decoder acceptance alone establishes level compliance.
 
## 3. Prospective complete field ledger (payload bit offsets, not serialized)
From syntax 147–336,343–353 and conventions uvlc lines340ff. Sequence 163 bits:
 
|offset|width|field|value|
|--:|--:|---|--:|
|0|3|seq_profile|0|
|3|1|still_picture|0|
|4|1|reduced_still_picture_header|0|
|5|1|timing_info_present_flag|1|
|6|32|num_units_in_display_tick|1|
|38|32|time_scale|9000|
|70|1|equal_picture_interval|1|
|71|17|num_ticks_per_picture_minus_1 (uvlc 299)|299|
|88|1|decoder_model_info_present_flag|0|
|89|1|initial_display_delay_present_flag|1|
|90|5|operating_points_cnt_minus_1|0|
|95|12|operating_point_idc[0]|0|
|107|5|seq_level_idx[0]|0|
|112|1|initial_display_delay_present_for_this_op[0]|1|
|113|4|initial_display_delay_minus_1[0]|0|
|117|4|frame_width_bits_minus_1|7|
|121|4|frame_height_bits_minus_1|7|
|125|8|max_frame_width_minus_1|191|
|133|8|max_frame_height_minus_1|255|
|141|1|frame_id_numbers_present_flag|0|
|142|1|use_128x128_superblock|0|
|143|1|enable_filter_intra|0|
|144|1|enable_intra_edge_filter|0|
|145|1|enable_interintra_compound|0|
|146|1|enable_masked_compound|0|
|147|1|enable_warped_motion|0|
|148|1|enable_dual_filter|0|
|149|1|enable_order_hint|0|
|150|1|seq_choose_screen_content_tools|0|
|151|1|seq_force_screen_content_tools|0|
|152|1|enable_superres|0|
|153|1|enable_cdef|0|
|154|1|enable_restoration|0|
|155|1|high_bitdepth|0|
|156|1|mono_chrome|0|
|157|1|color_description_present_flag|0|
|158|1|color_range|0|
|159|2|chroma_sample_position|0|
|161|1|separate_uv_delta_q|0|
|162|1|film_grain_params_present|0|
 
Inferred tier0, decoder_model_present_for_this_op0, frame ID length absent, order hints width0, jnt_comp/ref_frame_mvs absent, seq_force_integer_mv SELECT but screen tools false; bitdepth8 and subsampling1/1, 3 planes, no explicit color description. uvlc(299) has 8 leading zeros plus 9-bit representation of300. Required sequence trailing one at163, zeros164..167, payload21, total23 bytes. No per-frame decoder model or presentation fields, equal interval specified.
 
Frame header syntax 600–848,894–925,1004–1035,1053–1176,1180–1320,1413–1418,845:
 
|offset|width|field|value|
|--:|--:|---|--:|
|0|1|show_existing_frame|0|
|1|2|frame_type KEY|0|
|3|1|show_frame|1|
|4|1|disable_cdf_update|1|
|5|1|frame_size_override_flag|0|
|6|1|render_and_frame_size_different|0|
|7|1|uniform_tile_spacing_flag|1|
|8|1|increment_tile_cols_log2|0|
|9|1|increment_tile_rows_log2|0|
|10|8|base_q_idx|128|
|18|1|delta_coded YDc|0|
|19|1|delta_coded UDc|0|
|20|1|delta_coded UAc|0|
|21|1|using_qmatrix|0|
|22|1|segmentation_enabled|0|
|23|1|delta_q_present|0|
|24|6|loop_filter_level[0]|0|
|30|6|loop_filter_level[1]|0|
|36|3|loop_filter_sharpness|0|
|39|1|loop_filter_delta_enabled|0|
|40|1|tx_mode_select|0|
|41|1|reduced_tx_set|1|
 
Visible KEY infers showable false, error resilient true, refresh all eight slots, primary NONE, no reference idx or inter tools, no frame ID/order hint bits, screen content tools and intrabc off, no superres, dimensions from seq, render same, CDF end export disabled, initialized non-coeff/default CDF and past independence every frame. MiCols48/MiRows64, sbCols3/sbRows4; minLog2TileCols/minLog2Tiles0, maxLog2TileCols/Rows2; must emit zero first increment for each (unlike 64x64); TileColsLog2/RowsLog2=0, one tile, no context_update_tile_id or tile_size_bytes. Q positive/nonlossless; UV deltas inferred, no delta LF, no chroma filter levels due luma levels zero, no cdef/lr syntax, no reference selection/skip mode/global motion/grain. Keyframe force_integer_mv inferred1 but no signaling; no allow_warped_motion bit. Separate frame header uses trailing bits not frame-OBU byte alignment. Single tile group has no tile_start/end present bit, byte alignment no-op, last tile size=obu_size7; exit_symbol consumes its own termination. Full header ledger to be verified by independent reviewer, no bytes generated here.
 
## 4. Exact finite 48-symbol tile and termination existence (design calculation)
Raster SB traversal y=0..3,x=0..2, MiRow=16*y,MiCol=16*x. All full 64x64, half boundaries available even last SB because dimensions multiples of64. NONE partition enum0, BLOCK_64X64 enum12, skip1, DC luma enum0, UV DC enum0 (07 semantics 2507ff,2538,2613ff and UV mode table). One luma TX64x64 per block, one each chroma TX32x32 (06 3276–3308 and subsampled size table; 10 632–643); all chroma present. No additional symbols for filter, segment, palette, angle, delta, coefficients because selected flags/skip. Partition context0 at every SB (available neighbors same size, never smaller), Y mode contexts [0][0] and UV CflNotAllowed[DC] (64>32) throughout; skip context 0 at (0,0),1 on first row/column except origin,2 interior. Above/left reconstruction from previous raster SB valid; DC no neighbor=128; either or both available averages exactly128. Normative update of block context/decoded flags still required, no omitted actual reconstruction. Whole visible Y49152/U12288/V12288 predicted independently of decoder. Frame filters disabled. Each frame resets CDF; adaptation disabled. Rows pinned 10.additional.tables.md 1415 (partition),1617–1619(skip),1224–1225(Y),1309–1310(UV); parsing contexts 455–515,735–744. Exactly 12*4=48 symbols in ordered list partition0,skip1,Y0,UV0.
 
General finite inverse interval proof from 09 338–419 and 288–311, constants EC_PROB_SHIFT6, EC_MIN_PROB4 (03 185–186). Maintain loaded complemented-bit prefix integer P of length L and valid interval [lo,lo+R), initial L=15,lo=0,R=32768. For selected symbol s of N, set lower cur=((floor(R/256)*floor((32768-cdf[s])/64))>>1)+4*(N-s-1). Upper prev=R for s0, otherwise same formula at s−1. Need positive width W=prev−cur. For k=15−floorlog2(W), update lo=(lo+cur)*2^k, R=W*2^k,L+=k. Invariant: P−lo is the decoder SymbolValue before next symbol; complement of appended raw bits supplies the low k bits in renormalization (XOR formula). Thus the final interval has R>=32768. Choose a P in it congruent to 16383 mod32768; every interval of >=32768 consecutive integers contains one. Its last15 complemented bits are 0 then14 ones, so raw prefix has one then14 zeros beginning at bit L−15. Pad raw bytes with zero to ceil(L/8); the decoder consumes L bits, remaining SymbolMaxBits=8*ceil(L/8)−L>=0. Exit formula trailingBitPosition=L−15, one followed by zeros through end; maxbits>=−14. No search over arbitrary byte strings, no external bitstream/hardcoded tile. This is a mathematical existence proof and specified later finite encoder, not candidate code or emitted witness. Independent reviewer should verify exact inverse recurrence and termination, and later independent evaluator decode actual bytes with independent reference.
 
Prospective range-only calculation for the exact fixed 48 symbols (no lo/P or raw bitstream computed or emitted):
 
|SB x,y|skip ctx|renorm bits per 4 symbols|R after SB|
|---|--:|---|--:|
|0,0|0|1,5,1,1|56342|
|1,0|1|0,1,2,0|45054|
|2,0|1|1,1,1,0|36204|
|0,1|1|1,1,1,1|58264|
|1,1|2|0,1,1,0|40661|
|2,1|2|1,0,1,1|56694|
|0,2|1|0,1,1,1|45328|
|1,2|2|1,0,1,1|63026|
|2,2|2|0,0,2,0|43920|
|0,3|1|1,1,1,0|35250|
|1,3|2|1,0,1,1|48924|
|2,3|2|1,0,1,0|33867|
 
sum k=39,L=54,tile7B,SymbolMaxBits2,trailingBitPosition39. Worst-case 15+48*15=735 bits <=92 bytes even without this exact calculation; actual size must be verified in later candidate acceptance. No C02 implementation authorized yet.
 
## 5. Annex A/E exact profile and resource timing (P1b)
Annex A table 79/102 and 130–279,289–306: width192<=2048,height256<=1152,pic49152<=147456. One tile width192 height256, crop full>=8, area49152<=4096*2304, maxTileWidth4096, one column<=4, tiles<=8. Display interval 1/30: rate1474560<=4423680. Decode at MaxDecodeRate5529600, TimeToDecode=49152/5529600=2/225s=80/9000. Decoded interval same, rate5529600<=5529600; first-to-next and final previous interval defined for 2..4 TUs. SpeedAdj=5529600/4423680=1.25, MinCompBasis2, MinPicCompressRatio2.5; section2 ratio sufficient. Header rate under decode cadence112.5<=150, display30<=150, actual 2..4 OBU_FRAME_HEADER received over any one-second window <=4 (no duplicate headers), tile decode cadence112.5<=960 and any one-second window <=4. Distinguish finite received-header count per second from inverse instantaneous byte-arrival gap; spec A169–171 defines number received per second, not inverse gap. Even using decode-rate normalization, 49152*112.5=5529600<=588251136, temporal scaling factor1 since no scalability. Geometry minimum16x16. Profile bitrate factor1.0, bitrate and smoothing buffer both1,500,000 bits/s and bits. No rate/level claims outside this finite stream.
 
Annex E 138–182 resource availability: timing info present1, decoder model absent0, equal interval1, DispCT=1/9000, ticks/picture300 =>30fps. Explicit initial_display_delay_minus_1=0 (07 211–215), one decoded frame before first display, not inferred9 (short stream would not fill). Default encoder delay20000/90000=2/9, decoder delay70000/90000=7/9, low_delay0, ten buffers. First removal at 7/9; 2..4 visible keyframes each no previous-frame reads, each consumes distinct free buffer (<=4 distinct frame buffers at any time even retaining all prior display leases), refresh all eight refs to current frame; previous decoder refs released and no use after invalidation. Player refs may conservatively stay live until presentation; free capacity still >=6. No show-existing and no RAP parameter changes; E707–724 RAP delay consistency only schedule mode, not this mode. E746–755 minimum decode interval constraint only schedule mode; E758–780 presentation constraints apply. ScheduledRemoval[i]=Removal[i]=(7000+80*i)/9000. EndDecode[i]=(7080+80*i)/9000. InitialPresentationDelay=(7080)/9000, PresentationTime[i]=(7080+300*i)/9000; all are integral clock ticks, end<=display, display interval300/9000=1/30 >= max(49152/4423680=1/90,5529600/(150*4423680)=1/120). For last TU use previous interval. No VFR/modulo/RAP-relative timing ambiguity. Actual container PTS0..N−1, IVF rate30/1, strictly increasing. IVF overhead outside DFG.
 
DFG exact predicted bytes: first TD2+SEQ23+FH163+TG9=197; subsequent TD2+FH163+TG9=174. E103–115 includes all OBUs associated with DFG, including TD and sequence in first; no IVF bytes. DFG bits first1576, subsequent1392. LatestArrival[i]=Removal[i]−1<0 for all i<=3, first arrival0, subsequent first=max(previous last,latest)=previous last. Cumulative LastBitArrival[i]=(1576+1392*i)/1500000. For i=0..3: 1576,2968,4360,5752 bits cumulative; max arrival0.003834667s < first removal7/9s. All DFGs available at removal, strict no underflow; smoothing fullness increases from0 to total5752bits then decreases at each removal by exactly DFG bits; <=1.5Mbit buffer. Conservative size if 92B tile and one seq23: max DFG282 bytes, first282, subsequent259, four total1059B=8472bits; max arrival0.005648s still <7/9. Actual output must rederive DFG sizes and replay exact model, with bounds, every frame timing, decoder/player refs and no over/underflow. No hypothetical external timing input required.
 
## 6. Revised admission / later acceptance
Request independent closure of the single #13 P1 with the explicit alternate profile, not a waiver. Review padding legality, complete header offsets/inferred branches, all 12 SB CDF contexts and finite interval proof, Annex A/E rates/DFG/decode/presentation/refs and scope reduction to 2..4. If unresolved, keep C02 HOLD without blocking C01. No implementation/output or hidden authoring under this design remediation. After accepted, implement independent bounded writer from pinned spec, actual 2/3/4 video streams, candidate's own per-plane prediction/recon, exact header/entropy trace and actual level/DFG ledger, external libaom/dav1d dual decode and header trace, deterministic bytes and invalid/unsupported input rejection with no partial success. No source encoder invocation, arbitrary input, coefficient generation, third-party encoder code, quality or speed claim. C01 remains independently admitted; preserve its evidence. Full G05/G07 and production remain OPEN.
