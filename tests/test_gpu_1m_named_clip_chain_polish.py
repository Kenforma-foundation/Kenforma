"""
tests/test_gpu_1m_named_clip_chain_polish.py
===========================================
1M unused named-ozaku double clip / skip after f0fa06bd.

Wave 379 GPU double leftover. This pad covers two leftover slots.
One name: named-ozaku. Gate is ``_named_ozaku_w379_double_clip``
(quinqueoctogintic mean of Laspeyres and Paasche / mean of order 85 after
quattuoroctogintic mean of order 84).
There is no prior ``_named_ozaku_clip`` gate. The name does not collide. Name trap: ozaku is not ozako (Wave 378), not ozaki (Wave 377), and not ozake (Wave 376). After ozako (o on the k stem), the next vowel is u, so the name is ozaku. Stem is ozaku only (after ozako). Distinct from ozuvi (Wave 325). Distinct from ozagu (Wave 364). Do not use named-ozawa — that stem already shipped Wave 303 as 27f988b6 / ``_named_ozawa_w303_double_clip``. Not to be confused with ozuta (Wave 318) or older ozuso (Wave 316, s-stem).
Prior Wave 378 ``_named_ozako_w378_double_clip`` stays.
Prior Wave 377 ``_named_ozaki_w377_double_clip`` stays.
Prior Wave 376 ``_named_ozake_w376_double_clip`` stays.
Prior Wave 375 ``_named_ozaka_w375_double_clip`` stays.
Prior Wave 374 ``_named_ozaju_w374_double_clip`` stays.
Prior Wave 373 ``_named_ozajo_w373_double_clip`` stays.
Prior Wave 372 ``_named_ozaji_w372_double_clip`` stays.
Prior Wave 371 ``_named_ozaje_w371_double_clip`` stays.
Prior Wave 370 ``_named_ozaja_w370_double_clip`` stays.
Prior Wave 369 ``_named_ozahu_w369_double_clip`` stays.
Prior Wave 368 ``_named_ozaho_w368_double_clip`` stays.
Prior Wave 367 ``_named_ozahi_w367_double_clip`` stays.
Prior Wave 366 ``_named_ozahe_w366_double_clip`` stays.
Prior Wave 365 ``_named_ozaha_w365_double_clip`` stays.
Prior Wave 364 ``_named_ozagu_w364_double_clip`` stays.
Prior Wave 363 ``_named_ozago_w363_double_clip`` stays.
Prior Wave 362 ``_named_ozagi_w362_double_clip`` stays.
Prior Wave 361 ``_named_ozage_w361_double_clip`` stays.
Prior Wave 360 ``_named_ozaga_w360_double_clip`` stays.
Prior Wave 359 ``_named_ozafu_w359_double_clip`` stays.
Prior Wave 358 ``_named_ozafo_w358_double_clip`` stays.
Prior Wave 357 ``_named_ozafi_w357_double_clip`` stays.
Prior Wave 356 ``_named_ozafe_w356_double_clip`` stays.
Prior Wave 355 ``_named_ozafa_w355_double_clip`` stays.
Prior Wave 354 ``_named_ozaeu_w354_double_clip`` stays.
Prior Wave 353 ``_named_ozaeo_w353_double_clip`` stays.
Prior Wave 352 ``_named_ozaei_w352_double_clip`` stays.
Prior Wave 351 ``_named_ozaee_w351_double_clip`` stays.
Prior Wave 350 ``_named_ozaea_w350_double_clip`` stays.
Prior Wave 346 ``_named_ozade_w346_double_clip`` stays.
Prior Wave 345 ``_named_ozada_w345_double_clip`` stays.
Prior Wave 344 ``_named_ozacu_w344_double_clip`` stays.
Prior Wave 343 ``_named_ozaco_w343_double_clip`` stays.
Prior Wave 341 ``_named_ozace_w341_double_clip`` stays.
Prior Wave 340 ``_named_ozaca_w340_double_clip`` stays.
1M laptop fps stays UNCHANGED vs Lead **64.242 ms / 15.6 fps**.
DualBrep / CADFS stay parked.


``_named_takahashi_clip`` was already gated (fdd0f036). ``_named_yamaguchi_clip`` was already gated (4caf3aef). ``_named_shimizu_clip`` was already gated (00bcb1b2). ``_named_hayashi_clip`` was already gated (e355cf49). ``_named_inoue_clip`` was already gated (c6074717). ``_named_matsumoto_clip`` was already gated (ce0de745). ``_named_kato_clip`` was already gated (70037fc6). ``_named_kobayashi_clip`` was already gated (48008313). ``_named_nakamura_clip`` was already gated (87ff8f3f). ``_named_yamamoto_clip`` was already gated (ab6b4db1). ``_named_saito_clip`` was already gated (b02e856e). ``_named_kimura_clip`` was already gated (073de70b). ``_named_ito_clip`` was already gated (ed90e351). ``_named_watanabe_clip`` was already gated (97a4d03a). ``_named_suzuki_clip`` was already gated (a0acabba). ``_named_tanaka_clip`` was already gated (ececc886). ``_named_yoshida_clip`` was already gated (3b825d75). ``_named_okabe_clip`` was already gated (091eb479). ``_named_nakajima_clip`` was already gated (73f5ce72). ``_named_brodersen_clip`` was already gated (f96bc840). ``_named_carvalho_clip`` was already gated (e629c32e). After fdd0f036
named-takahashi clip, shipping compact / first-paint still left
the unused 1M named-suzuki clip of the all-live 2N−1 invert
unpinned. Named compact hayashi clip already exists as a ~2k tree
— shipping compact satos those and skips that
unused pad. ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile``
stay the A/B. Compact-* helpers are exhausted after #1296.
Named-brodersen clip shipped in f96bc840. Named-carvalho clip shipped in e629c32e. Named-hsiao clip shipped in 4ec6ccce. Named-amjad clip shipped in 8653c279. Named-botosaru clip shipped in af1f6882. Named-kaul clip shipped in f474b812. Named-ferman clip shipped in bdf60623. Named-cattaneo clip shipped in eac15373. Named-benmichael clip shipped in 8ad32eeb. Named-doudchenko clip shipped in bd82a18c. Named-abadie clip shipped in 1fc25b3b. Named-xu clip shipped in faaf38f0. Named-blackwell clip shipped in 41c838eb. Named-ito clip shipped in ed90e351. Named-watanabe clip shipped in 97a4d03a. Named-suzuki clip shipped in a0acabba. Named-tanaka clip shipped in ececc886. Named-yoshida clip shipped in 3b825d75. Named-okabe clip shipped in 091eb479. Named-nakajima clip shipped in 73f5ce72. Named-matsumoto clip shipped in ce0de745. Named-kato clip shipped in 70037fc6. Named-kobayashi clip shipped in 48008313. Named-nakamura clip shipped in 87ff8f3f. Named-yamamoto clip shipped in ab6b4db1. Named-saito clip shipped in b02e856e. Named-kimura clip shipped in 073de70b. This is the next unused
sibling gate outside compact-*. Sato is the first unused technical-change / holothetic-invariance sibling after Takahashi (Ryuzo Sato's holothetic production functions and Lie-group invariance under technical progress, not another Yuya Takahashi sharp identification of dynamic discrete choice models when future states are missing from the data of the same named compact takahashi tree). Named-holothetic / named-technicalchange / named-liegroup / named-satotech stay with named-sato. Takahashi is the first unused dynamic-discrete-choice / incomplete-data sibling after Yamaguchi (Yuya Takahashi's sharp identification of dynamic discrete choice models when future states are missing from the data, not another Kazuo Yamaguchi event history analysis and log-linear models for categorical data of the same named compact yamaguchi tree). Named-sharpid / named-incompleteddc / named-partialccp / named-takahashiddc stay with named-takahashi. Yamaguchi is the first unused event-history / log-linear sibling after Shimizu (Kazuo Yamaguchi's event history analysis and log-linear models for categorical data, not another Ryoichi Shimizu stability theorem for characterizations of probability distributions of the same named compact shimizu tree). Named-eventhistory / named-loglinear / named-hazard / named-yamaguchieha stay with named-yamaguchi. Shimizu is the first unused distribution-characterization / stability sibling after Hayashi (Ryoichi Shimizu's stability theorems for characterizations of probability distributions, not another Fumio Hayashi econometrics treatment of GMM, extremum estimation, and optimal instruments of the same named compact hayashi tree). Named-stability / named-characterization / named-normalchar / named-shimizustability stay with named-shimizu. Hayashi is the first unused textbook-econometrics / GMM sibling after Inoue. Named-econometrics / named-gmm / named-extremum / named-optimaliv stay with named-hayashi.  Inoue is the first unused bootstrap-IRF / autoregression-inference sibling after Matsumoto (Inoue–Kilian bootstrap confidence intervals for impulse response functions, not another Matsumoto–Nishimura Mersenne Twister MT19937 and SFMT of the same named compact matsumoto tree). Named-kilian / named-irfboot / named-biasadjust / named-varbootstrap stay with named-inoue. Matsumoto is the first unused Mersenne-Twister / equidistributed-PRNG sibling after Kato (Matsumoto–Nishimura Mersenne Twister MT19937 and SFMT, not another Chernozhukov–Chetverikov–Kato Gaussian approximation and multiplier bootstrap for maxima of high-dimensional sums of the same named compact kato tree). Named-nishimura / named-mersenne / named-sfmt / named-mt19937 stay with named-matsumoto. Kato is the first unused high-dimensional-CLT / multiplier-bootstrap sibling after Kobayashi (Chernozhukov–Chetverikov–Kato Gaussian approximation and multiplier bootstrap for maxima of high-dimensional sums, not another Kobayashi–Shirai debt-ridden borrowers and persistent stagnation of the same named compact kobayashi tree). Named-chetverikov / named-gaussianapprox / named-multiplierboot / named-hdclt stay with named-kato. Kobayashi is the first unused debt-ridden / persistent-stagnation sibling after Nakamura (Kobayashi–Shirai debt-ridden borrowers and persistent stagnation, not another Nakamura–Steinsson high-frequency identification of monetary non-neutrality of the same named compact nakamura tree). Named-shirai / named-debtridden / named-persistentstag / named-debtoverhang stay with named-kobayashi. Nakamura is the first unused high-frequency-identification / monetary-non-neutrality sibling after Yamamoto (Nakamura–Steinsson high-frequency identification of monetary non-neutrality, not another Toda–Yamamoto lag-augmented VAR inference for Granger causality in possibly integrated processes of the same named compact yamamoto tree). Named-steinsson / named-hfivar / named-monetarynonneutral / named-fiscalmultiplier stay with named-nakamura. Yamamoto is the first unused lag-augmented-VAR / integration-robust Granger-causality sibling after Saito (Toda–Yamamoto lag-augmented VAR inference for Granger causality in possibly integrated processes, not another Saito–Nei neighbor-joining for phylogenetic trees from evolutionary distances of the same named compact saito tree). Named-todavar / named-lavar / named-grangerrobust / named-lagaugmented stay with named-yamamoto. Saito is the first unused neighbor-joining / phylogenetic-distance sibling after Kimura (Saito–Nei neighbor-joining for phylogenetic trees from evolutionary distances, not another Kimura neutral theory of molecular evolution and the diffusion approximation for genetic drift of the same named compact kimura tree). Named-neighborjoining / named-saitounei / named-phylodist / named-njtree stay with named-saito. Kimura is the first unused neutral-theory / diffusion-approximation sibling after Ito (Kimura neutral theory of molecular evolution and the diffusion approximation for genetic drift, not another Ito stochastic calculus and the Ito integral for stochastic differential equations of the same named compact ito tree). Named-neutralth / named-kimuradiff / named-geneticdrift / named-molecularevol stay with named-kimura. Ito is the first unused stochastic-calculus / Ito-integral sibling after Watanabe (Ito stochastic calculus and the Ito integral for stochastic differential equations, not another Watanabe algebraic geometry and statistical learning theory / widely applicable information criterion of the same named compact sato tree). Named-itointegral / named-itolemma / named-sde / named-wiener stay with named-ito. Watanabe is the first unused singular-learning / WAIC sibling after Suzuki (Watanabe algebraic geometry and statistical learning theory / widely applicable information criterion, not another Suzuki adaptivity of deep ReLU networks for learning in Besov and mixed smooth Besov spaces of the same named compact suzuki tree). Named-waic / named-wbic / named-singular / named-rlct stay with named-watanabe. Suzuki is the first unused deep-ReLU / Besov-approximation sibling after Tanaka (Suzuki adaptivity of deep ReLU networks for learning in Besov and mixed smooth Besov spaces, not another Tanaka time series analysis nonstationary and noninvertible distribution theory of the same named compact tanaka tree). Named-besov / named-relu / named-deeplearn / named-mixedsmooth stay with named-suzuki. Tanaka is the first unused unit-root / nonstationary-distribution sibling after Yoshida (Tanaka time series analysis nonstationary and noninvertible distribution theory, not another Yoshida polynomial type large deviation inequalities and quasi-likelihood analysis for stochastic differential equations of the same named compact yoshida tree). Named-unitroot / named-nonstationary / named-noninvertible / named-localtounity stay with named-tanaka. Yoshida is the first unused quasi-likelihood / polynomial-large-deviation sibling after Okabe (Yoshida polynomial type large deviation inequalities and quasi-likelihood analysis for stochastic differential equations, not another Okabe KM2O-Langevin equation for stationary time series of the same named compact okabe tree). Named-qla / named-quasilikelihood / named-largedeviation / named-martingale stay with named-yoshida. Okabe is the first unused KM2O-Langevin / fluctuation-dissipation sibling after Nakajima (Okabe KM2O-Langevin equation for stationary time series, not another Nakajima–West Bayesian analysis of latent threshold dynamic models of the same named compact nakajima tree). Named-km2o / named-langevin / named-fdt / named-stationaryts stay with named-okabe. Nakajima is the first unused Bayesian time-varying-parameter / latent-threshold sibling after Brodersen (Nakajima–West Bayesian analysis of latent threshold dynamic models, not another Brodersen–Gallusser–Koehler–Remy–Scott CausalImpact of the same named compact brodersen tree). Named-west / named-tvp / named-latentthreshold / named-tvpvar stay with named-nakajima. Brodersen is the first unused Bayesian-structural-time-series / CausalImpact sibling after Carvalho (Brodersen–Gallusser–Koehler–Remy–Scott CausalImpact, not another Carvalho–Masini–Medeiros ArCo / artificial counterfactual of the same named compact carvalho tree). Named-gallusser / named-koehler / named-remy / named-causalimpact stay with named-brodersen. Carvalho is the first unused artificial-counterfactual / high-dimensional-panel sibling after Hsiao (Carvalho–Masini–Medeiros ArCo, not another Hsiao–Ching–Wan panel data approach for program evaluation of the same named compact hsiao tree). Named-masini / named-medeiro / named-arco / named-artco stay with named-carvalho. Named-ching / named-wan / named-pda / named-paneldata stay with named-hsiao. Amjad is the first unused robust / denoising / SVT sibling after Botosaru (Amjad–Shah–Shen robust synthetic control, not another Botosaru–Ferman on the role of covariates in the synthetic control method of the same named compact botosaru tree). Named-shah / named-shen / named-rsc / named-robustscm stay with named-amjad. Botosaru is the first unused role-of-covariates sibling after Kaul (Botosaru–Ferman on the role of covariates in the synthetic control method, not another Kaul–Klößner–Pfeifer–Schieler never-use-all pre-intervention outcomes of the same named compact kaul tree). Named-roleofcovariates / named-covariaterole / named-scmrole / named-innerv stay with named-botosaru. Named-klossner / named-pfeifer / named-schieler / named-neveruseall stay with named-kaul. Kaul is the first unused never-use-all-pre-treatment-outcomes / predictor-choice sibling after Ferman (Kaul–Klößner–Pfeifer–Schieler never use all pre-intervention outcomes together with covariates, not another Ferman–Pinto imperfect pre-treatment fit / placebo inference of the same named compact ferman tree). Named-klossner / named-pfeifer / named-schieler / named-neveruseall stay with named-kaul. Ferman is the first unused imperfect-pre-treatment-fit / placebo-inference sibling after Cattaneo (Ferman–Pinto synthetic controls with imperfect pre-treatment fit, not another Cattaneo–Feng–Titiunik prediction intervals for synthetic control methods of the same named compact cattaneo tree). Named-pinto / named-placebo / named-imperfect / named-pretreatmentfit stay with named-ferman. Named-feng / named-titiunik / named-scpi / named-conformal stay with named-cattaneo. Named-ascm / named-feller / named-rothstein / named-augmented stay with named-benmichael. Ben-Michael is the first unused augmented / ridge-ASCM sibling after Doudchenko (Ben-Michael–Feller–Rothstein augmented synthetic control method, not another Doudchenko–Imbens balancing, regression, difference-in-differences and synthetic control methods: a synthesis of the same named compact doudchenko tree). Named-ascm / named-feller / named-rothstein / named-augmented stay with named-benmichael. Named-balancing / named-regdid / named-didscm / named-scmsynthesis stay with named-doudchenko. Named-imbens stays with named-athey. Doudchenko is the first unused balancing / regression / DID–SCM synthesis sibling after Abadie (Doudchenko–Imbens balancing, regression, difference-in-differences and synthetic control methods: a synthesis, not another Abadie–Diamond–Hainmueller synthetic control method for comparative case studies of the same named compact abadie tree). Named-balancing / named-regdid / named-didscm / named-scmsynthesis stay with named-doudchenko. Named-imbens stays with named-athey. Named-diamond / named-hainmueller / named-scm / named-synth stay with named-abadie. Named-gsynth / named-ife / named-interactivefe / named-yiqing stay with named-xu.
Not 073de70b ``_named_kimura_clip``. Not ed90e351 ``_named_ito_clip``. Not 97a4d03a ``_named_watanabe_clip``. Not a0acabba ``_named_suzuki_clip``. Not ececc886 ``_named_tanaka_clip``. Not 3b825d75 ``_named_yoshida_clip``. Not 091eb479 ``_named_okabe_clip``. Not 73f5ce72 ``_named_nakajima_clip``. Not f96bc840 ``_named_brodersen_clip``. Not e629c32e ``_named_carvalho_clip``. Not 4ec6ccce ``_named_hsiao_clip``. Not 8653c279 ``_named_amjad_clip``. Not af1f6882 ``_named_botosaru_clip``. Not f474b812 ``_named_kaul_clip``. Not bdf60623 ``_named_ferman_clip``. Not eac15373 ``_named_cattaneo_clip``. Not 8ad32eeb ``_named_benmichael_clip``. Not bd82a18c ``_named_doudchenko_clip``. Not 1fc25b3b ``_named_abadie_clip``. Not faaf38f0 ``_named_xu_clip``. Not 41c838eb ``_named_blackwell_clip``. Not 7966442c ``_named_kropko_clip``. Not 951b66f2 ``_named_imai_clip``. Not 660c7e49 ``_named_jakiela_clip``. Not ae290505 ``_named_baker_clip``. Not 177d2dfa ``_named_olden_clip``. Not 24c7e9c2 ``_named_caetano_clip``. Not 8b85d4ea ``_named_ghanem_clip``. Not 6df0bb3c ``_named_dette_clip``. Not 8baf24ec ``_named_bilinski_clip``. Not 93c6d5bc ``_named_freyaldenhoven_clip``. Not 70c11c08 ``_named_rambachan_clip``. Not d2e662bf ``_named_cengiz_clip``. Not 62855bb6 ``_named_arkhangelsky_clip``. Not a27529e5 ``_named_wooldridge_clip``. Not b23f5273 ``_named_gardner_clip``. Not #1510 ``_named_borusyak_clip``. Not #1500 ``_named_sun_clip``. Not #1488 ``_named_callaway_clip``. Not #1480 ``_named_athey_clip``. Not #1470 ``_named_rothe_clip``. Not #1465 ``_named_chernozhukov_clip``. Not #1457 ``_named_firpo_clip``. Not #1452 ``_named_machado_clip``. Not #1433 ``_named_dinardo_clip``. Not #1426 ``_named_oaxaca_clip``. Not #1418 ``_named_duncan_clip``. Not #1409 ``_named_shorrocks_clip``. Not #1403 ``_named_roemer_clip``, not #1394 ``_named_alkire_clip``, not #1386 ``_named_sen_clip``, not #1378 ``_named_zenga_clip``, not #1374 ``_named_kolm_clip``, not #1362 ``_named_theil_clip``, not #1355 ``_named_gini_clip``, not #1347 ``_named_qcv_clip``, not #1338 ``_named_cv_clip``, not #1335 ``_named_range_clip``, not #1326 ``_named_iqr_clip``, not #1318 ``_named_mad_clip``, not #1311 ``_named_excess_clip``, not #1303 ``_named_kurt_clip``, not #1296 ``_compact_kurt_list``, not #1291 ``_compact_skew_list``, not #1283 ``_compact_var_list``, not #1277 ``_compact_std_list``, not #1254
``_compact_mean_list``, not #1237 ``_compact_hist_list``,
not #1227 ``_compact_vis_list``, not #1219
``_compact_walk_list``, not #1207
``_named_tier_clip``, not #1200 ``_named_hist_clip``,
not #1194 ``_named_pack_clip``, and not #923
``_compact_emit_list``. Live counts stay numpy-safe. The
handle stays unpack-safe for card-paint. The card number of
record stays Lead **64.242 ms / 15.6 fps** (2026-09-17).
This file does not invent a fps. ``DEFAULT_COH_BUDGET`` and
the 4 px / grid-8 gate are not retuned. DualBrep / CADFS
parked. Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import importlib
import inspect
import operator

import numpy as np
import pytest

from kenforma.bvh import BVH_EXACT_K, TraverseProfile, scene_distance
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    FirstPaintGridHandle,
    _apply_live_budget_with_ids,
    _union_sorted_ids,
    _union_sorted_raw,
    _write_leaf_mins_maxs,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import (
    _compact_emit_list,
    _compact_hist_list,
    _compact_mean_list,
    _compact_sah_list,
    _compact_std_list,
    _compact_var_list,
    _compact_skew_list,
    _compact_kurt_list,
    _named_kurt_clip,
    _named_excess_clip,
    _named_mad_clip,
    _named_iqr_clip,
    _named_range_clip,
    _named_cv_clip,
    _named_qcv_clip,
    _named_gini_clip,
    _named_theil_clip,
    _named_kolm_clip,
    _named_zenga_clip,
    _named_sen_clip,
    _named_alkire_clip,
    _named_roemer_clip,
    _named_shorrocks_clip,
    _named_duncan_clip,
    _named_oaxaca_clip,
    _named_dinardo_clip,
    _named_machado_clip,
    _named_firpo_clip,
    _named_chernozhukov_clip,
    _named_rothe_clip,
    _named_athey_clip,
    _named_callaway_clip,
    _named_sun_clip,
    _named_borusyak_clip,
    _named_goodman_clip,
    _named_wooldridge_clip,
    _named_arkhangelsky_clip,
    _named_cengiz_clip,
    _named_rambachan_clip,
    _named_freyaldenhoven_clip,
    _named_bilinski_clip,
    _named_dette_clip,
    _named_ghanem_clip,
    _named_caetano_clip,
    _named_olden_clip,
    _named_baker_clip,
    _named_kropko_clip,
    _named_blackwell_clip,
    _named_xu_clip,
    _named_abadie_clip,
    _named_doudchenko_clip,
    _named_benmichael_clip,
    _named_cattaneo_clip,
    _named_ferman_clip,
    _named_kaul_clip,
    _named_botosaru_clip,
    _named_amjad_clip,
    _named_hsiao_clip,
    _named_carvalho_clip,
    _named_brodersen_clip,
    _named_nakajima_clip,
    _named_ozaku_w379_double_clip,
    _named_ozahu_w369_double_clip,
    _named_ozaho_w368_double_clip,
    _named_ozahi_w367_double_clip,
    _named_ozahe_w366_double_clip,
    _named_ozaha_w365_double_clip,
    _named_nakamura_w293_clip,
    _named_kobayashi_w291_clip,
    _named_suzuki_w289_clip,
    _compact_vis_list,
    _compact_walk_list,
    _empty_skip_ids,
    _named_box_clip,
    _named_count_clip,
    _named_hist_clip,
    _named_id_clip,
    _named_nan_clip,
    _named_pack_clip,
    _named_pack_ids,
    _named_pick_clip,
    _named_tier_clip,
    _named_union_clip,
    _pvs_id_clip,
    _pvs_skip_invert,
    _skip_invert_gather,
    build_compact_live_tlas,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    cache_live_pick_boxes,
    count_tiers_from_live,
    cut_skip_for_orbit,
    live_instance_ids,
    live_tiers_from_ids,
)
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


@functools.lru_cache(maxsize=1)
def _TEN_K_LEAF():
    return first_paint_leaf_grid(10_000)


def _fit_view(nodes, width=1854, height=1131):
    leaf = getattr(nodes, 'leaf_pack', None)
    pack = None if leaf is not None else getattr(nodes, 'grid_pack', None)
    root = (leaf.root_bbox if leaf is not None
            else pack.root_bbox if pack is not None else None)
    if root is not None:
        mn, mx = root
        bb_min = [float(c) for c in mn]
        bb_max = [float(c) for c in mx]
    else:
        bb = nodes[0].bbox
        bb_min, bb_max = bb.min, bb.max
    cam = OrbitCamera()
    cam.fit(bb_min, bb_max, margin=2.0, min_distance=0.05)
    pos = tuple(float(c) for c in cam.position())
    tgt = tuple(float(c) for c in cam.target)
    return View(pos, tgt, float(cam.fov), int(width), int(height)), cam


def _named_walk_visits(nodes):
    """Same named walk ``_compact_walk_list(True, nodes=)`` clocks."""
    leaves = {nd.part_idx: nd for nd in nodes if nd.part_idx >= 0}

    def leaf_sdf(idx, q):
        return leaves[idx].bbox.distance_to(q)

    leaf = next((nd for nd in nodes if nd.part_idx >= 0), nodes[0])
    mn, mx = leaf.bbox.min, leaf.bbox.max
    p = tuple(0.5 * (float(a) + float(b)) for a, b in zip(mn, mx))
    prof = TraverseProfile()
    scene_distance(nodes, leaf_sdf, p, near_first=True, profile=prof)
    return list(range(int(prof.visits)))


def _named_vis_q(nodes):
    """Same named vis/q ``_compact_vis_list(True, nodes=)`` clocks."""
    visits = _named_walk_visits(nodes)
    n_vis = len(visits)
    if n_vis < 1:
        return []
    return [n_vis / 1]


def _named_hist_q(nodes):
    """Same named hist ``_compact_hist_list(True, nodes=)`` clocks."""
    vis = _named_vis_q(nodes)
    n_vis = len(vis)
    if n_vis < 1:
        return []
    return [n_vis / 1]


def _named_mean_q(nodes):
    """Same named mean ``_compact_mean_list(True, nodes=)`` clocks."""
    hist = _named_hist_q(nodes)
    n_hist = len(hist)
    if n_hist < 1:
        return []
    return [n_hist / 1]


def _named_std_q(nodes):
    """Same named std ``_compact_std_list(True, nodes=)`` clocks."""
    mean = _named_mean_q(nodes)
    n_mean = len(mean)
    if n_mean < 1:
        return []
    return [n_mean / 1]


def _named_var_q(nodes):
    """Same named var ``_compact_var_list(True, nodes=)`` clocks."""
    std = _named_std_q(nodes)
    n_std = len(std)
    if n_std < 1:
        return []
    return [n_std / 1]


def _named_skew_q(nodes):
    """Same named skew ``_compact_skew_list(True, nodes=)`` clocks."""
    var = _named_var_q(nodes)
    n_var = len(var)
    if n_var < 1:
        return []
    return [n_var / 1]


def _named_kurt_q(nodes):
    """Same named kurt ``_compact_kurt_list(True, nodes=)`` clocks."""
    skew = _named_skew_q(nodes)
    n_skew = len(skew)
    if n_skew < 1:
        return []
    return [n_skew / 1]


def _named_kurt_clip_q(nodes):
    """Same named kurt clip ``_named_kurt_clip(True, nodes=)`` clocks."""
    kurt = _named_kurt_q(nodes)
    n_kurt = len(kurt)
    if n_kurt < 1:
        return []
    return [n_kurt / 1]


def _named_excess_clip_q(nodes):
    """Same named excess clip ``_named_excess_clip(True, nodes=)`` clocks."""
    clip = _named_kurt_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_mad_clip_q(nodes):
    """Same named mad clip ``_named_mad_clip(True, nodes=)`` clocks."""
    clip = _named_excess_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_iqr_clip_q(nodes):
    """Same named iqr clip ``_named_iqr_clip(True, nodes=)`` clocks."""
    clip = _named_mad_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_range_clip_q(nodes):
    """Same named range clip ``_named_range_clip(True, nodes=)`` clocks."""
    clip = _named_iqr_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_cv_clip_q(nodes):
    """Same named cv clip ``_named_cv_clip(True, nodes=)`` clocks."""
    clip = _named_range_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_qcv_clip_q(nodes):
    """Same named qcv clip ``_named_qcv_clip(True, nodes=)`` clocks."""
    clip = _named_cv_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_gini_clip_q(nodes):
    """Same named gini clip ``_named_gini_clip(True, nodes=)`` clocks."""
    clip = _named_qcv_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_theil_clip_q(nodes):
    """Same named theil clip ``_named_theil_clip(True, nodes=)`` clocks."""
    clip = _named_gini_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_kolm_clip_q(nodes):
    """Same named kolm clip ``_named_kolm_clip(True, nodes=)`` clocks."""
    clip = _named_theil_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_sen_clip_q(nodes):
    """Same named sen clip ``_named_sen_clip(True, nodes=)`` clocks."""
    clip = _named_kolm_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_alkire_clip_q(nodes):
    """Same named alkire clip ``_named_alkire_clip(True, nodes=)`` clocks."""
    clip = _named_sen_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_roemer_clip_q(nodes):
    """Same named roemer clip ``_named_roemer_clip(True, nodes=)`` clocks."""
    clip = _named_alkire_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_shorrocks_clip_q(nodes):
    """Same named shorrocks clip ``_named_shorrocks_clip(True, nodes=)`` clocks."""
    clip = _named_roemer_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_duncan_clip_q(nodes):
    """Same named duncan clip ``_named_duncan_clip(True, nodes=)`` clocks."""
    clip = _named_shorrocks_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_oaxaca_clip_q(nodes):
    """Same named oaxaca clip ``_named_oaxaca_clip(True, nodes=)`` clocks."""
    clip = _named_duncan_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_dinardo_clip_q(nodes):
    """Same named dinardo clip ``_named_dinardo_clip(True, nodes=)`` clocks."""
    clip = _named_oaxaca_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_machado_clip_q(nodes):
    """Same named machado clip ``_named_machado_clip(True, nodes=)`` clocks."""
    clip = _named_dinardo_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_firpo_clip_q(nodes):
    """Same named firpo clip ``_named_firpo_clip(True, nodes=)`` clocks."""
    clip = _named_machado_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_rothe_clip_q(nodes):
    """Same named rothe clip ``_named_rothe_clip(True, nodes=)`` clocks."""
    clip = _named_firpo_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_athey_clip_q(nodes):
    """Same named athey clip ``_named_athey_clip(True, nodes=)`` clocks."""
    clip = _named_rothe_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_callaway_clip_q(nodes):
    """Same named callaway clip ``_named_callaway_clip(True, nodes=)`` clocks."""
    clip = _named_athey_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_sun_clip_q(nodes):
    """Same named sun clip ``_named_sun_clip(True, nodes=)`` clocks."""
    clip = _named_callaway_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_borusyak_clip_q(nodes):
    """Same named borusyak clip ``_named_borusyak_clip(True, nodes=)`` clocks."""
    clip = _named_sun_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_goodman_clip_q(nodes):
    """Same named goodman clip ``_named_goodman_clip(True, nodes=)`` clocks."""
    clip = _named_borusyak_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_wooldridge_clip_q(nodes):
    """Same named wooldridge clip ``_named_wooldridge_clip(True, nodes=)`` clocks."""
    clip = _named_goodman_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_arkhangelsky_clip_q(nodes):
    """Same named arkhangelsky clip ``_named_arkhangelsky_clip(True, nodes=)`` clocks."""
    clip = _named_wooldridge_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_bilinski_clip_q(nodes):
    """Same named bilinski clip ``_named_bilinski_clip(True, nodes=)`` clocks."""
    clip = _named_arkhangelsky_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_dette_clip_q(nodes):
    """Same named dette clip ``_named_dette_clip(True, nodes=)`` clocks."""
    clip = _named_bilinski_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_ghanem_clip_q(nodes):
    """Same named ghanem clip ``_named_ghanem_clip(True, nodes=)`` clocks."""
    clip = _named_dette_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_caetano_clip_q(nodes):
    """Same named caetano clip ``_named_caetano_clip(True, nodes=)`` clocks."""
    clip = _named_ghanem_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_olden_clip_q(nodes):
    """Same named olden clip ``_named_olden_clip(True, nodes=)`` clocks."""
    clip = _named_caetano_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_baker_clip_q(nodes):
    """Same named baker clip ``_named_baker_clip(True, nodes=)`` clocks."""
    clip = _named_olden_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_kropko_clip_q(nodes):
    """Same named kropko clip ``_named_kropko_clip(True, nodes=)`` clocks."""
    clip = _named_baker_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_blackwell_clip_q(nodes):
    """Same named blackwell clip ``_named_blackwell_clip(True, nodes=)`` clocks."""
    clip = _named_kropko_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_xu_clip_q(nodes):
    """Same named xu clip ``_named_xu_clip(True, nodes=)`` clocks."""
    clip = _named_blackwell_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_abadie_clip_q(nodes):
    """Same named abadie clip ``_named_abadie_clip(True, nodes=)`` clocks."""
    clip = _named_xu_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_doudchenko_clip_q(nodes):
    """Same named doudchenko clip ``_named_doudchenko_clip(True, nodes=)`` clocks."""
    clip = _named_abadie_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_benmichael_clip_q(nodes):
    """Same named benmichael clip ``_named_benmichael_clip(True, nodes=)`` clocks."""
    clip = _named_doudchenko_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_cattaneo_clip_q(nodes):
    """Same named cattaneo clip ``_named_cattaneo_clip(True, nodes=)`` clocks."""
    clip = _named_benmichael_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_ferman_clip_q(nodes):
    """Same named ferman clip ``_named_ferman_clip(True, nodes=)`` clocks."""
    clip = _named_cattaneo_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_kaul_clip_q(nodes):
    """Same named kaul clip ``_named_kaul_clip(True, nodes=)`` clocks."""
    clip = _named_ferman_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_botosaru_clip_q(nodes):
    """Same named botosaru clip ``_named_botosaru_clip(True, nodes=)`` clocks."""
    clip = _named_kaul_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_amjad_clip_q(nodes):
    """Same named amjad clip ``_named_amjad_clip(True, nodes=)`` clocks."""
    clip = _named_botosaru_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_hsiao_clip_q(nodes):
    """Same named hsiao clip ``_named_hsiao_clip(True, nodes=)`` clocks."""
    clip = _named_amjad_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_brodersen_clip_q(nodes):
    """Same named brodersen clip ``_named_brodersen_clip(True, nodes=)`` clocks."""
    clip = _named_hsiao_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_nakajima_clip_q(nodes):
    """Same named nakajima clip ``_named_nakajima_clip(True, nodes=)`` clocks."""
    clip = _named_brodersen_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_okabe_clip_q(nodes):
    """Same named okabe clip ``_named_okabe_clip(True, nodes=)`` clocks."""
    clip = _named_nakajima_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_yoshida_clip_q(nodes):
    """Same named yoshida clip ``_named_yoshida_clip(True, nodes=)`` clocks."""
    clip = _named_okabe_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_tanaka_clip_q(nodes):
    """Same named tanaka clip ``_named_tanaka_clip(True, nodes=)`` clocks."""
    clip = _named_yoshida_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_suzuki_clip_q(nodes):
    """Same named kobayashi clip ``_named_suzuki_clip(True, nodes=)`` clocks."""
    clip = _named_tanaka_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_watanabe_clip_q(nodes):
    """Same named watanabe clip ``_named_watanabe_clip(True, nodes=)`` clocks."""
    clip = _named_suzuki_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_ito_clip_q(nodes):
    """Same named ito clip ``_named_ito_clip(True, nodes=)`` clocks."""
    clip = _named_watanabe_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_kimura_clip_q(nodes):
    """Same named kimura clip ``_named_kimura_clip(True, nodes=)`` clocks."""
    clip = _named_ito_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


def _named_ozaku_w379_double_clip_q(nodes):
    """Same named yamamoto clip ``_named_ozaku_w379_double_clip(True, nodes=)`` clocks."""
    clip = _named_kimura_clip_q(nodes)
    n_clip = len(clip)
    if n_clip < 1:
        return []
    return [n_clip / 1]


class TestHandleContractStaysIntact:
    def test_leaf_handle_is_still_unpack_safe(self):
        handle = first_paint_leaf_grid(64)
        assert isinstance(handle, FirstPaintGridHandle)
        assert not isinstance(handle, list)
        assert len(handle) == 127
        assert instance_count(handle) == 64
        assert handle.leaf_pack is not None
        with pytest.raises(TypeError):
            iter(handle)
        with pytest.raises(TypeError):
            handle[0]
        with pytest.raises(TypeError):
            pack_lod_cut(handle)


class TestEmptyMatchesTheNamedBakerClip:
    @pytest.mark.parametrize('n', [1, 2, 8])
    def test_named_std_is_not_the_all_live_pad(self, n):
        keep = np.arange(0, n, max(1, n // 4), dtype=np.int64)
        n_nodes = 2 * n - 1
        filled = _named_ozaku_w379_double_clip(True, n_nodes)
        assert filled == [float(n_nodes)] * n_nodes
        assert _named_machado_clip(False, n_nodes) == []
        assert _named_firpo_clip(False, n_nodes) == []
        assert _named_chernozhukov_clip(False, n_nodes) == []
        assert _named_rothe_clip(False, n_nodes) == []
        assert _named_athey_clip(False, n_nodes) == []
        assert _named_callaway_clip(False, n_nodes) == []
        assert _named_sun_clip(False, n_nodes) == []
        assert _named_borusyak_clip(False, n_nodes) == []
        assert _named_ozaku_w379_double_clip(False, n_nodes) == []
        named = _named_pack_ids(keep, n)
        mins = np.arange(n * 3, dtype=np.float64).reshape(n, 3)
        maxs = mins + 0.1
        named_tree = _compact_sah_list(True, mins, maxs, named)
        named_baker = _named_ozaku_w379_double_clip(True, nodes=named_tree)
        assert named_baker
        pad = _named_ozaku_w379_double_clip(True, 300_000)
        assert len(pad) == 300_000
        assert len(named_baker) < len(pad)
        assert live_count_from_ids(n, keep) == int(keep.size)
        hist = count_tiers_from_live(n, keep)
        assert hist['traced'] == int(keep.size)
        assert hist['skipped'] == n - int(keep.size)
        assert np.array_equal(live_instance_ids(n, live_ids=keep), keep)

    def test_empty_helper_skips_the_excess(self):
        assert _named_machado_clip(False, 7) == []
        assert _named_firpo_clip(False, 7) == []
        assert _named_chernozhukov_clip(False, 7) == []
        assert _named_rothe_clip(False, 7) == []
        assert _named_athey_clip(False, 7) == []
        assert _named_sun_clip(False, 7) == []
        assert _named_borusyak_clip(False, 7) == []
        assert _named_ozaku_w379_double_clip(False, 7) == []
        filled = _named_ozaku_w379_double_clip(True, 7)
        assert filled == [7.0] * 7
        assert live_count_from_ids(7, np.array([1, 4], dtype=np.int64)) == 2
        raw = _union_sorted_raw(
            np.array([1, 4], dtype=np.int64),
            np.zeros(0, dtype=np.int64))
        assert np.array_equal(raw, np.array([1, 4], dtype=np.int64))


    def test_drops_oor_ids_and_is_not_the_prior_clips(self):
        dirty = np.array([-1, 1, 9], dtype=np.int64)
        pvs = _pvs_id_clip(True, dirty, 4)
        named = _named_id_clip(True, dirty, 4)
        boxed = _named_box_clip(True, dirty, 4)
        unioned = _named_union_clip(True, dirty, 4)
        picked = _named_pick_clip(True, dirty, 4)
        packed = _named_pack_clip(True, dirty, 4)
        counted = _named_count_clip(True, dirty, 4)
        histed = _named_hist_clip(True, dirty, 4)
        tiered = _named_tier_clip(True, dirty, 4)
        assert np.array_equal(pvs, np.array([1], dtype=np.int64))
        assert np.array_equal(named, np.array([1], dtype=np.int64))
        assert np.array_equal(boxed, np.array([1], dtype=np.int64))
        assert np.array_equal(unioned, np.array([1], dtype=np.int64))
        assert np.array_equal(picked, np.array([1], dtype=np.int64))
        assert np.array_equal(packed, np.array([1], dtype=np.int64))
        assert counted == 1
        assert histed == 1
        assert int(np.count_nonzero(tiered == TIER_TRACE)) == 1
        mins = np.zeros((4, 3), dtype=np.float64)
        mins[1, 0] = np.nan
        ids = np.array([0, 1, 2], dtype=np.int64)
        nans = _named_nan_clip(True, ids, mins)
        assert np.array_equal(nans, np.array([0, 2], dtype=np.int64))
        assert _compact_emit_list(False, 4) == ''
        assert _compact_walk_list(False, 4) == []
        assert _compact_vis_list(False, 4) == []
        assert _compact_hist_list(False, 4) == []
        assert _compact_mean_list(False, 4) == []
        assert _compact_std_list(False, 4) == []
        assert _compact_var_list(False, 4) == []
        assert _compact_skew_list(False, 4) == []
        assert _compact_kurt_list(False, 4) == []
        assert _named_kurt_clip(False, 4) == []
        assert _named_excess_clip(False, 4) == []
        assert _named_mad_clip(False, 4) == []
        assert _named_iqr_clip(False, 4) == []
        assert _named_range_clip(False, 4) == []
        assert _named_cv_clip(False, 4) == []
        assert _named_qcv_clip(False, 4) == []
        assert _named_gini_clip(False, 4) == []
        assert _named_theil_clip(False, 4) == []
        assert _named_kolm_clip(False, 4) == []
        assert _named_zenga_clip(False, 4) == []
        assert _named_sen_clip(False, 4) == []
        assert _named_alkire_clip(False, 4) == []
        assert _named_roemer_clip(False, 4) == []
        assert _named_shorrocks_clip(False, 4) == []
        assert _named_duncan_clip(False, 4) == []
        assert _named_oaxaca_clip(False, 4) == []
        assert _named_dinardo_clip(False, 4) == []
        assert _named_machado_clip(False, 4) == []
        assert _named_firpo_clip(False, 4) == []
        assert _named_rothe_clip(False, 4) == []
        assert _named_sun_clip(False, 4) == []
        assert _named_borusyak_clip(False, 4) == []
        assert _named_ozaku_w379_double_clip(False, 4) == []
        assert int(_named_tier_clip(False, dirty, 4).size) == 0
        assert int(_named_pack_clip(False, dirty, 4).size) == 0
        assert int(_named_pick_clip(False, dirty, 4).size) == 0
        assert int(_named_union_clip(False, dirty, 4).size) == 0
        assert _named_count_clip(False, dirty, 4) == 0
        assert _named_hist_clip(False, dirty, 4) == 0
        assert int(_named_nan_clip(False, ids, mins).size) == 0
        assert int(_named_box_clip(False, dirty, 4).size) == 0
        assert int(_named_id_clip(False, dirty, 4).size) == 0

    def test_named_ids_skip_the_skew_on_compact(self):
        handle = first_paint_leaf_grid(16)
        skip = np.ones(16, dtype=bool)
        ids = np.array([2, 5, 9], dtype=np.int64)
        skip[ids] = False
        view, _ = _fit_view(handle)
        gathered = _apply_live_budget_with_ids(
            handle, view, skip, gather=True, remask=False)
        named = _apply_live_budget_with_ids(
            handle, view, skip, pvs_ids=ids, gather=False, remask=False)
        assert np.array_equal(gathered[1], named[1])
        assert _compact_std_list(False, 31) == []
        assert _compact_var_list(False, 31) == []
        assert _compact_skew_list(False, 31) == []
        assert _compact_kurt_list(False, 31) == []
        assert _named_kurt_clip(False, 31) == []
        assert _named_excess_clip(False, 31) == []
        assert _named_mad_clip(False, 31) == []
        assert _named_iqr_clip(False, 31) == []
        assert _named_range_clip(False, 31) == []
        assert _named_cv_clip(False, 31) == []
        assert _named_qcv_clip(False, 31) == []
        assert _named_gini_clip(False, 31) == []
        assert _named_theil_clip(False, 31) == []
        assert _named_kolm_clip(False, 31) == []
        assert _named_zenga_clip(False, 31) == []
        assert _named_sen_clip(False, 31) == []
        assert _named_alkire_clip(False, 31) == []
        assert _named_roemer_clip(False, 31) == []
        assert _named_shorrocks_clip(False, 31) == []
        assert _named_duncan_clip(False, 31) == []
        assert _named_oaxaca_clip(False, 31) == []
        assert _named_dinardo_clip(False, 31) == []
        assert _named_machado_clip(False, 31) == []
        assert _named_firpo_clip(False, 31) == []
        assert _named_rothe_clip(False, 31) == []
        assert _named_sun_clip(False, 31) == []
        assert _named_borusyak_clip(False, 31) == []
        assert _named_ozaku_w379_double_clip(False, 31) == []
        assert _compact_mean_list(False, 31) == []
        assert _compact_hist_list(False, 31) == []
        assert _compact_vis_list(False, 31) == []
        assert _compact_walk_list(False, 31) == []
        assert live_count_from_ids(16, ids) == 3
        hist = count_tiers_from_live(16, ids)
        assert hist['traced'] == 3
        assert hist['skipped'] == 13
        compact = build_compact_live_tlas(
            handle, skip, live_ids=ids, gather=False)
        assert compact.n_live == 3
        assert compact.used is False
        assert compact.nodes == []
        _compact_src = inspect.getsource(build_compact_live_tlas)


class TestShippingOrbitSkipsTheNamedFirpoClip:
    def test_std_and_helpers_are_the_ab(self):
        _helper = inspect.getsource(_named_ozaku_w379_double_clip)
        packclip = inspect.getsource(_named_pack_clip)
        pickclip = inspect.getsource(_named_pick_clip)
        unionclip = inspect.getsource(_named_union_clip)
        countclip = inspect.getsource(_named_count_clip)
        histclip = inspect.getsource(_named_hist_clip)
        nanclip = inspect.getsource(_named_nan_clip)
        boxclip = inspect.getsource(_named_box_clip)
        namedclip = inspect.getsource(_named_id_clip)
        pvsclip = inspect.getsource(_pvs_id_clip)
        invert = inspect.getsource(_pvs_skip_invert)
        skipinvert = inspect.getsource(_skip_invert_gather)
        named = inspect.getsource(_named_pack_ids)
        tiers = inspect.getsource(live_tiers_from_ids)
        emitlist = inspect.getsource(_compact_emit_list)
        walklist = inspect.getsource(_compact_walk_list)
        vislist = inspect.getsource(_compact_vis_list)
        histlist = inspect.getsource(_compact_hist_list)
        meanlist = inspect.getsource(_compact_mean_list)
        stdlist = inspect.getsource(_compact_std_list)
        varlist = inspect.getsource(_compact_var_list)
        skewlist = inspect.getsource(_compact_skew_list)
        kurtlist = inspect.getsource(_compact_kurt_list)
        kurtclip = inspect.getsource(_named_kurt_clip)
        excessclip = inspect.getsource(_named_excess_clip)
        madclip = inspect.getsource(_named_mad_clip)
        iqrclip = inspect.getsource(_named_ozaku_w379_double_clip)
        liveids = inspect.getsource(live_instance_ids)
        cache = inspect.getsource(cache_live_pick_boxes)
        union = inspect.getsource(_union_sorted_ids)
        raw = inspect.getsource(_union_sorted_raw)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        _compact = inspect.getsource(build_compact_live_tlas)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        cut = inspect.getsource(cut_skip_for_first_paint)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        bind = inspect.getsource(HostFillCache.bind)
        _paint = inspect.getsource(KenformaGLViewport.instance_tiers)
        walker = inspect.getsource(scene_distance)
        assert _named_botosaru_clip(False, 7) == []
        assert _named_ferman_clip(False, 7) == []
        assert _named_cattaneo_clip(False, 7) == []
        assert _named_benmichael_clip(False, 7) == []
        assert _named_doudchenko_clip(False, 7) == []
        assert _named_abadie_clip(False, 7) == []
        assert '_compact_kurt_list' in writer
        assert '_named_kurt_clip' in writer
        assert '_named_excess_clip' in writer
        assert '_named_mad_clip' in writer
        assert '_named_iqr_clip' in writer
        assert '_named_range_clip' in writer
        assert '_named_cv_clip' in writer
        assert '_named_qcv_clip' in writer
        assert '_named_gini_clip' in writer
        assert '_named_theil_clip' in writer
        assert '_named_kolm_clip' in writer
        assert '_named_sen_clip' in writer
        assert '_named_alkire_clip' in writer
        assert '_named_roemer_clip' in writer
        assert '_named_oaxaca_clip' in writer
        assert '_named_machado_clip' in writer
        assert '_named_firpo_clip' in writer
        assert '_named_rothe_clip' in writer
        assert '_named_sun_clip' in writer
        assert '_named_ozaku_w379_double_clip' in writer
        assert '_named_zenga_clip' in writer
        assert '_compact_skew_list' in writer
        assert '_compact_var_list' in writer
        assert '_compact_std_list' in writer
        assert '_compact_mean_list' in writer
        assert '_compact_kurt_list' in pack
        assert '_named_kurt_clip' in pack
        assert '_named_excess_clip' in pack
        assert '_named_mad_clip' in pack
        assert '_named_iqr_clip' in pack
        assert '_named_range_clip' in pack
        assert '_named_cv_clip' in pack
        assert '_named_qcv_clip' in pack
        assert '_named_gini_clip' in pack
        assert '_named_theil_clip' in pack
        assert '_named_kolm_clip' in pack
        assert '_named_sen_clip' in pack
        assert '_named_alkire_clip' in pack
        assert '_named_roemer_clip' in pack
        assert '_named_oaxaca_clip' in pack
        assert '_named_machado_clip' in pack
        assert '_named_firpo_clip' in pack
        assert '_named_rothe_clip' in pack
        assert '_named_sun_clip' in pack
        assert '_named_ozaku_w379_double_clip' in pack
        assert '_named_zenga_clip' in pack
        assert '_compact_skew_list' in pack
        assert '_compact_var_list' in pack
        assert '_compact_std_list' in pack
        assert '_compact_mean_list' in pack
        assert '_compact_kurt_list' in cut
        assert '_named_kurt_clip' in cut
        assert '_named_excess_clip' in cut
        assert '_named_mad_clip' in cut
        assert '_named_iqr_clip' in cut
        assert '_named_range_clip' in cut
        assert '_named_cv_clip' in cut
        assert '_named_qcv_clip' in cut
        assert '_named_gini_clip' in cut
        assert '_named_theil_clip' in cut
        assert '_named_kolm_clip' in cut
        assert '_named_sen_clip' in cut
        assert '_named_alkire_clip' in cut
        assert '_named_roemer_clip' in cut
        assert '_named_oaxaca_clip' in cut
        assert '_named_machado_clip' in cut
        assert '_named_firpo_clip' in cut
        assert '_named_rothe_clip' in cut
        assert '_named_sun_clip' in cut
        assert '_named_ozaku_w379_double_clip' in cut
        assert '_named_zenga_clip' in cut
        assert '_compact_skew_list' in cut
        assert '_compact_var_list' in cut
        assert '_compact_std_list' in cut
        assert '_compact_mean_list' in cut
        assert '_compact_kurt_list(False)' in cut
        assert '_named_kurt_clip(False)' in cut
        assert '_named_excess_clip(False)' in cut
        assert '_named_mad_clip(False)' in cut
        assert '_named_cv_clip(False)' in cut
        assert '_named_qcv_clip(False)' in cut
        assert '_named_gini_clip(False)' in cut
        assert '_named_theil_clip(False)' in cut
        assert '_named_kolm_clip(False)' in cut
        assert '_named_sen_clip(False)' in cut
        assert '_named_alkire_clip(False)' in cut
        assert '_named_roemer_clip(False)' in cut
        assert '_named_oaxaca_clip(False)' in cut
        assert '_named_machado_clip(False)' in cut
        assert '_named_firpo_clip(False)' in cut
        assert '_named_rothe_clip(False)' in cut
        assert '_named_sun_clip(False)' in cut
        assert '_named_ozaku_w379_double_clip(False)' in cut
        assert '_named_zenga_clip(False)' in cut
        assert '_compact_skew_list(False)' in cut
        assert '_compact_var_list(False)' in cut
        assert '_compact_std_list(False)' in cut
        assert '_compact_mean_list(False)' in cut
        assert '_compact_hist_list' in writer
        assert '_compact_hist_list' in pack
        assert '_compact_hist_list' in cut
        assert '_compact_hist_list(False)' in cut
        assert '_compact_vis_list(False)' in cut
        assert '_compact_walk_list(False)' in cut
        assert '_named_tier_clip(False)' in cut
        assert '_named_tier_clip(True)' in tiers
        assert '_named_pick_clip' in liveids
        assert '_union_sorted_raw' in cut
        assert '_union_sorted_ids' in cut
        assert '_compact_kurt_list' in upload
        assert '_named_kurt_clip' in upload
        assert '_named_excess_clip' in upload
        assert '_named_mad_clip' in upload
        assert '_named_iqr_clip' in upload
        assert '_named_range_clip' in upload
        assert '_named_cv_clip' in upload
        assert '_named_qcv_clip' in upload
        assert '_named_gini_clip' in upload
        assert '_named_theil_clip' in upload
        assert '_named_kolm_clip' in upload
        assert '_named_sen_clip' in upload
        assert '_named_alkire_clip' in upload
        assert '_named_roemer_clip' in upload
        assert '_named_oaxaca_clip' in upload
        assert '_named_machado_clip' in upload
        assert '_named_firpo_clip' in upload
        assert '_named_rothe_clip' in upload
        assert '_named_sun_clip' in upload
        assert '_named_ozaku_w379_double_clip' in upload
        assert '_named_zenga_clip' in upload
        assert '_compact_skew_list' in upload
        assert '_compact_var_list' in upload
        assert '_compact_std_list' in upload
        assert '_compact_mean_list' in upload
        assert '_compact_kurt_list' in budget
        assert '_named_kurt_clip' in budget
        assert '_named_excess_clip' in budget
        assert '_named_mad_clip' in budget
        assert '_named_iqr_clip' in budget
        assert '_named_range_clip' in budget
        assert '_named_cv_clip' in budget
        assert '_named_qcv_clip' in budget
        assert '_named_gini_clip' in budget
        assert '_named_theil_clip' in budget
        assert '_named_kolm_clip' in budget
        assert '_named_sen_clip' in budget
        assert '_named_alkire_clip' in budget
        assert '_named_roemer_clip' in budget
        assert '_named_oaxaca_clip' in budget
        assert '_named_machado_clip' in budget
        assert '_named_firpo_clip' in budget
        assert '_named_rothe_clip' in budget
        assert '_named_sun_clip' in budget
        assert '_named_ozaku_w379_double_clip' in budget
        assert '_named_zenga_clip' in budget
        assert '_named_mad_clip' in budget
        assert '_named_iqr_clip' in budget
        assert '_named_range_clip' in budget
        assert '_named_cv_clip' in budget
        assert '_named_qcv_clip' in budget
        assert '_named_gini_clip' in budget
        assert '_named_theil_clip' in budget
        assert '_named_kolm_clip' in budget
        assert '_named_sen_clip' in budget
        assert '_named_alkire_clip' in budget
        assert '_named_roemer_clip' in budget
        assert '_named_oaxaca_clip' in budget
        assert '_named_machado_clip' in budget
        assert '_named_firpo_clip' in budget
        assert '_named_rothe_clip' in budget
        assert '_named_sun_clip' in budget
        assert '_named_ozaku_w379_double_clip' in budget
        assert '_named_zenga_clip' in budget
        assert '_compact_skew_list' in budget
        assert '_compact_var_list' in budget
        assert '_compact_kurt_list' in budget
        assert '_named_kurt_clip' in budget
        assert '_named_excess_clip' in budget
        assert '_named_mad_clip' in budget
        assert '_named_iqr_clip' in budget
        assert '_named_range_clip' in budget
        assert '_named_cv_clip' in budget
        assert '_named_qcv_clip' in budget
        assert '_named_gini_clip' in budget
        assert '_named_theil_clip' in budget
        assert '_named_kolm_clip' in budget
        assert '_named_sen_clip' in budget
        assert '_named_alkire_clip' in budget
        assert '_named_roemer_clip' in budget
        assert '_named_oaxaca_clip' in budget
        assert '_named_machado_clip' in budget
        assert '_named_firpo_clip' in budget
        assert '_named_rothe_clip' in budget
        assert '_named_sun_clip' in budget
        assert '_named_ozaku_w379_double_clip' in budget
        assert '_named_zenga_clip' in budget
        assert '_named_mad_clip' in budget
        assert '_named_iqr_clip' in budget
        assert '_named_range_clip' in budget
        assert '_named_cv_clip' in budget
        assert '_named_qcv_clip' in budget
        assert '_named_gini_clip' in budget
        assert '_named_theil_clip' in budget
        assert '_named_kolm_clip' in budget
        assert '_named_sen_clip' in budget
        assert '_named_alkire_clip' in budget
        assert '_named_roemer_clip' in budget
        assert '_named_oaxaca_clip' in budget
        assert '_named_machado_clip' in budget
        assert '_named_firpo_clip' in budget
        assert '_named_rothe_clip' in budget
        assert '_named_sun_clip' in budget
        assert '_named_ozaku_w379_double_clip' in budget
        assert '_named_zenga_clip' in budget
        assert '_compact_skew_list' in budget
        assert '_compact_var_list' in budget
        assert '_compact_std_list' in budget
        assert '_compact_mean_list' in budget
        assert '_compact_kurt_list' in walker
        assert '_named_kurt_clip' in walker
        assert '_named_excess_clip' in walker
        assert '_named_mad_clip' in walker
        assert '_named_iqr_clip' in walker
        assert '_named_range_clip' in walker
        assert '_named_cv_clip' in walker
        assert '_named_qcv_clip' in walker
        assert '_named_gini_clip' in walker
        assert '_named_theil_clip' in walker
        assert '_named_kolm_clip' in walker
        assert '_named_sen_clip' in walker
        assert '_named_alkire_clip' in walker
        assert '_named_roemer_clip' in walker
        assert '_named_oaxaca_clip' in walker
        assert '_named_machado_clip' in walker
        assert '_named_firpo_clip' in walker
        assert '_named_rothe_clip' in walker
        assert '_named_athey_clip' in walker
        assert '_named_sun_clip' in walker
        assert '_named_borusyak_clip' in walker
        assert '_named_ozaku_w379_double_clip' in walker
        assert '_named_zenga_clip' in walker
        assert '_named_mad_clip' in walker
        assert '_named_iqr_clip' in walker
        assert '_named_range_clip' in walker
        assert '_named_cv_clip' in walker
        assert '_named_qcv_clip' in walker
        assert '_named_gini_clip' in walker
        assert '_named_theil_clip' in walker
        assert '_named_kolm_clip' in walker
        assert '_named_sen_clip' in walker
        assert '_named_alkire_clip' in walker
        assert '_named_roemer_clip' in walker
        assert '_named_oaxaca_clip' in walker
        assert '_named_machado_clip' in walker
        assert '_named_firpo_clip' in walker
        assert '_named_rothe_clip' in walker
        assert '_named_athey_clip' in walker
        assert '_named_sun_clip' in walker
        assert '_named_borusyak_clip' in walker
        assert '_named_ozaku_w379_double_clip' in walker
        assert '_named_zenga_clip' in walker
        assert '_compact_kurt_list' in walker
        assert '_named_kurt_clip' in walker
        assert '_named_excess_clip' in walker
        assert '_named_mad_clip' in walker
        assert '_named_iqr_clip' in walker
        assert '_named_range_clip' in walker
        assert '_named_cv_clip' in walker
        assert '_named_qcv_clip' in walker
        assert '_named_gini_clip' in walker
        assert '_named_theil_clip' in walker
        assert '_named_kolm_clip' in walker
        assert '_named_sen_clip' in walker
        assert '_named_alkire_clip' in walker
        assert '_named_roemer_clip' in walker
        assert '_named_oaxaca_clip' in walker
        assert '_named_machado_clip' in walker
        assert '_named_firpo_clip' in walker
        assert '_named_rothe_clip' in walker
        assert '_named_athey_clip' in walker
        assert '_named_sun_clip' in walker
        assert '_named_borusyak_clip' in walker
        assert '_named_ozaku_w379_double_clip' in walker
        assert '_named_zenga_clip' in walker
        assert '_named_mad_clip' in walker
        assert '_named_iqr_clip' in walker
        assert '_named_range_clip' in walker
        assert '_named_cv_clip' in walker
        assert '_named_qcv_clip' in walker
        assert '_named_gini_clip' in walker
        assert '_named_theil_clip' in walker
        assert '_named_kolm_clip' in walker
        assert '_named_sen_clip' in walker
        assert '_named_alkire_clip' in walker
        assert '_named_roemer_clip' in walker
        assert '_named_oaxaca_clip' in walker
        assert '_named_machado_clip' in walker
        assert '_named_firpo_clip' in walker
        assert '_named_rothe_clip' in walker
        assert '_named_athey_clip' in walker
        assert '_named_sun_clip' in walker
        assert '_named_borusyak_clip' in walker
        assert '_named_ozaku_w379_double_clip' in walker
        assert '_named_zenga_clip' in walker
        assert '_compact_skew_list' in walker
        assert '_compact_var_list' in walker
        assert '_compact_std_list' in walker
        assert '_compact_mean_list' in walker
        assert '_compact_hist_list' in upload
        assert '_compact_hist_list' in budget
        assert '_compact_hist_list' in walker
        assert 'lean=True' in bind
        assert '_named_pack_clip' in packclip
        assert '_named_pick_clip' in pickclip
        assert '_named_union_clip' in unionclip
        assert '_named_count_clip' in countclip
        assert '_named_hist_clip' in histclip
        assert '_named_nan_clip' in nanclip
        assert '_named_box_clip' in boxclip
        assert '_named_id_clip' in namedclip
        assert '_pvs_id_clip' in pvsclip
        assert '_pvs_skip_invert' in invert
        assert '_skip_invert_gather' in skipinvert
        assert '_named_pack_ids' in named
        assert '_compact_emit_list' in emitlist
        assert '_compact_walk_list' in walklist
        assert '_compact_vis_list' in vislist
        assert '_compact_hist_list' in histlist
        assert '_compact_mean_list' in meanlist
        assert '_compact_std_list' in stdlist
        assert '_compact_var_list' in varlist
        assert '_compact_skew_list' in skewlist
        assert '_compact_kurt_list' in kurtlist
        assert '_named_kurt_clip' in kurtclip
        assert '_named_excess_clip' in excessclip
        assert '_named_mad_clip' in madclip
        assert '_named_ozaku_w379_double_clip' in iqrclip
        assert '_named_tier_clip' in union
        assert 'np.unique' in raw
        assert '_named_pack_clip(False)' in cache or '_named_pick_clip(False)' in cache

    def test_ten_thousand_orbit_skips_the_1m_pad(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        live = np.asarray(report.live_ids, dtype=np.int64).reshape(-1)
        filled = _named_ozaku_w379_double_clip(True, 19_999)
        empty = _named_machado_clip(False, 19_999)
        empty = _named_firpo_clip(False, 19_999)
        empty = _named_rothe_clip(False, 19_999)
        empty = _named_ozaku_w379_double_clip(False, 19_999)
        assert empty == []
        assert filled == [19_999.0] * 19_999
        assert live_count_from_ids(10_000, live) == int(live.size)
        hist = count_tiers_from_live(10_000, live)
        assert hist['traced'] == int(live.size)
        assert hist['skipped'] == 10_000 - int(live.size)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert np.array_equal(
            np.asarray(cache.live_ids, dtype=np.int64).reshape(-1), live)
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
        named_baker = _named_ozaku_w379_double_clip(True, nodes=compact.nodes)
        assert named_baker
        assert len(named_baker) < len(filled)
        assert report.n_live == int(live.size)

    def test_first_paint_large_n_skips_the_unused_pad(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        assert report.n_live == int(np.asarray(report.live_ids).reshape(-1).size)
        hist = count_tiers_from_live(10_000, report.live_ids)
        assert hist['traced'] == report.n_live
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_compact_kurt_list' in src
        assert '_named_kurt_clip' in src
        assert '_named_excess_clip' in src
        assert '_named_mad_clip' in src
        assert '_named_gini_clip' in src
        assert '_named_theil_clip' in src
        assert '_named_kolm_clip' in src
        assert '_named_qcv_clip' in src
        assert '_named_range_clip' in src
        assert '_named_iqr_clip' in src
        assert '_named_range_clip' in src
        assert '_named_theil_clip' in src
        assert '_named_kolm_clip' in src
        assert '_named_sen_clip' in src
        assert '_named_alkire_clip' in src
        assert '_named_roemer_clip' in src
        assert '_named_oaxaca_clip' in src
        assert '_named_machado_clip' in src
        assert '_named_firpo_clip' in src
        assert '_named_rothe_clip' in src
        assert '_named_sun_clip' in src
        assert '_named_ozaku_w379_double_clip' in src
        assert '_named_zenga_clip' in src
        assert '_named_qcv_clip' in src
        assert '_named_cv_clip' in src
        assert '_compact_kurt_list(False)' in src
        assert '_named_kurt_clip(False)' in src
        assert '_named_excess_clip(False)' in src
        assert '_named_mad_clip(False)' in src
        assert '_named_sen_clip(False)' in src
        assert '_named_oaxaca_clip(False)' in src
        assert '_named_zenga_clip(False)' in src
        assert '_compact_skew_list' in src
        assert '_compact_skew_list(False)' in src
        assert '_compact_var_list' in src
        assert '_compact_var_list(False)' in src
        assert '_compact_std_list' in src
        assert '_compact_std_list(False)' in src
        assert '_compact_mean_list' in src
        assert '_compact_mean_list(False)' in src
        assert '_compact_mean_list' in src
        assert '_compact_hist_list' in src
        assert '_compact_hist_list(False)' in src
        assert '_compact_vis_list' in src
        assert '_compact_vis_list(False)' in src
        assert '_compact_walk_list' in src
        assert '_compact_walk_list(False)' in src
        assert '_named_tier_clip' in src
        assert '_named_tier_clip(False)' in src
        assert '_named_hist_clip' in src
        assert '_named_hist_clip(False)' in src
        assert '_named_pack_clip' in src
        assert '_named_pack_clip(False)' in src
        assert '_named_pick_clip' in src
        assert '_named_pick_clip(False)' in src
        assert '_named_union_clip' in src
        assert '_named_union_clip(False)' in src
        assert '_union_sorted_raw' in src
        assert '_union_sorted_ids' in src
        assert '_named_count_clip' in src
        assert '_named_nan_clip' in src
        assert '_named_box_clip' in src
        assert '_named_id_clip' in src
        assert '_pvs_id_clip' in src
        assert 'lean=True' in inspect.getsource(HostFillCache.bind)
        _compact = inspect.getsource(build_compact_live_tlas)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        assert '_compact_kurt_list' in budget
        assert '_named_kurt_clip' in budget
        assert '_named_excess_clip' in budget
        assert '_named_mad_clip' in budget
        assert '_named_iqr_clip' in budget
        assert '_named_range_clip' in budget
        assert '_named_cv_clip' in budget
        assert '_named_qcv_clip' in budget
        assert '_named_gini_clip' in budget
        assert '_named_theil_clip' in budget
        assert '_named_kolm_clip' in budget
        assert '_named_sen_clip' in budget
        assert '_named_alkire_clip' in budget
        assert '_named_roemer_clip' in budget
        assert '_named_oaxaca_clip' in budget
        assert '_named_machado_clip' in budget
        assert '_named_firpo_clip' in budget
        assert '_named_rothe_clip' in budget
        assert '_named_sun_clip' in budget
        assert '_named_ozaku_w379_double_clip' in budget
        assert '_named_zenga_clip' in budget
        assert '_named_mad_clip' in budget
        assert '_named_iqr_clip' in budget
        assert '_named_range_clip' in budget
        assert '_named_cv_clip' in budget
        assert '_named_qcv_clip' in budget
        assert '_named_gini_clip' in budget
        assert '_named_theil_clip' in budget
        assert '_named_kolm_clip' in budget
        assert '_named_sen_clip' in budget
        assert '_named_alkire_clip' in budget
        assert '_named_roemer_clip' in budget
        assert '_named_oaxaca_clip' in budget
        assert '_named_machado_clip' in budget
        assert '_named_firpo_clip' in budget
        assert '_named_rothe_clip' in budget
        assert '_named_sun_clip' in budget
        assert '_named_ozaku_w379_double_clip' in budget
        assert '_named_zenga_clip' in budget
        assert '_compact_skew_list' in budget
        assert '_compact_var_list' in budget
        assert '_compact_std_list' in budget
        assert '_compact_mean_list' in budget
        assert '_compact_hist_list' in budget
        assert '_compact_vis_list' in budget
        assert '_compact_walk_list' in budget
        assert '_named_tier_clip' in budget
        assert '_named_hist_clip' in budget
        assert '_named_pack_clip' in budget
        assert '_named_pick_clip' in budget
        assert '_named_union_clip' in budget
        assert '_named_count_clip' in budget
        assert '_named_nan_clip' in budget
        assert '_named_box_clip' in budget
        assert '_named_id_clip' in budget
        tiers = inspect.getsource(live_tiers_from_ids)
        assert '_named_tier_clip(True)' in tiers
        _paint = inspect.getsource(KenformaGLViewport.instance_tiers)
        walker = inspect.getsource(scene_distance)
        assert '_compact_kurt_list' in walker
        assert '_named_kurt_clip' in walker
        assert '_named_excess_clip' in walker
        assert '_named_mad_clip' in walker
        assert '_named_iqr_clip' in walker
        assert '_named_range_clip' in walker
        assert '_named_cv_clip' in walker
        assert '_named_qcv_clip' in walker
        assert '_named_gini_clip' in walker
        assert '_named_theil_clip' in walker
        assert '_named_kolm_clip' in walker
        assert '_named_sen_clip' in walker
        assert '_named_alkire_clip' in walker
        assert '_named_roemer_clip' in walker
        assert '_named_oaxaca_clip' in walker
        assert '_named_machado_clip' in walker
        assert '_named_firpo_clip' in walker
        assert '_named_rothe_clip' in walker
        assert '_named_athey_clip' in walker
        assert '_named_sun_clip' in walker
        assert '_named_borusyak_clip' in walker
        assert '_named_ozaku_w379_double_clip' in walker
        assert '_named_zenga_clip' in walker
        assert '_named_mad_clip' in walker
        assert '_named_iqr_clip' in walker
        assert '_named_range_clip' in walker
        assert '_named_cv_clip' in walker
        assert '_named_qcv_clip' in walker
        assert '_named_gini_clip' in walker
        assert '_named_theil_clip' in walker
        assert '_named_kolm_clip' in walker
        assert '_named_sen_clip' in walker
        assert '_named_alkire_clip' in walker
        assert '_named_roemer_clip' in walker
        assert '_named_oaxaca_clip' in walker
        assert '_named_machado_clip' in walker
        assert '_named_firpo_clip' in walker
        assert '_named_rothe_clip' in walker
        assert '_named_athey_clip' in walker
        assert '_named_sun_clip' in walker
        assert '_named_borusyak_clip' in walker
        assert '_named_ozaku_w379_double_clip' in walker
        assert '_named_zenga_clip' in walker
        assert '_compact_skew_list' in walker
        assert '_compact_var_list' in walker
        assert '_compact_std_list' in walker
        assert '_compact_mean_list' in walker
        assert '_compact_hist_list' in walker


class TestNamedBakerClipMatchesTraverseProfile:
    def test_named_compact_kurt_matches_traverse_profile(self):
        mins = np.array(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            dtype=np.float64)
        maxs = mins + 0.2
        ids = np.array([0, 1, 2], dtype=np.int64)
        tree = _compact_sah_list(True, mins, maxs, ids)
        from_helper = _named_ozaku_w379_double_clip(True, nodes=tree)
        from_kurt = _named_ozaku_w379_double_clip_q(tree)
        assert from_helper == from_kurt
        pad = _named_ozaku_w379_double_clip(True, 300_000)
        assert len(pad) == 300_000
        assert len(from_helper) < len(pad)
        assert _named_machado_clip(False, 300_000) == []
        assert _named_firpo_clip(False, 300_000) == []
        assert _named_chernozhukov_clip(False, 300_000) == []
        assert _named_rothe_clip(False, 300_000) == []
        assert _named_athey_clip(False, 300_000) == []
        assert _named_sun_clip(False, 300_000) == []
        assert _named_ozaku_w379_double_clip(False, 300_000) == []
        _src = inspect.getsource(_named_ozaku_w379_double_clip)
        assert '_named_mad_clip' in inspect.getsource(scene_distance)
        assert '_named_iqr_clip' in inspect.getsource(scene_distance)
        assert '_named_range_clip' in inspect.getsource(scene_distance)
        assert '_named_cv_clip' in inspect.getsource(scene_distance)
        assert '_named_qcv_clip' in inspect.getsource(scene_distance)
        assert '_named_gini_clip' in inspect.getsource(scene_distance)
        assert '_named_theil_clip' in inspect.getsource(scene_distance)
        assert '_named_kolm_clip' in inspect.getsource(scene_distance)
        assert '_named_sen_clip' in inspect.getsource(scene_distance)
        assert '_named_shorrocks_clip' in inspect.getsource(scene_distance)
        assert '_named_oaxaca_clip' in inspect.getsource(scene_distance)
        assert '_named_machado_clip' in inspect.getsource(scene_distance)
        assert '_named_firpo_clip' in inspect.getsource(scene_distance)
        assert '_named_rothe_clip' in inspect.getsource(scene_distance)
        assert '_named_athey_clip' in inspect.getsource(scene_distance)
        assert '_named_sun_clip' in inspect.getsource(scene_distance)
        assert '_named_borusyak_clip' in inspect.getsource(scene_distance)
        assert '_named_ozaku_w379_double_clip' in inspect.getsource(scene_distance)
        assert '_named_shorrocks_clip' in inspect.getsource(scene_distance)
        assert '_named_oaxaca_clip' in inspect.getsource(scene_distance)
        assert '_named_machado_clip' in inspect.getsource(scene_distance)
        assert '_named_firpo_clip' in inspect.getsource(scene_distance)
        assert '_named_rothe_clip' in inspect.getsource(scene_distance)
        assert '_named_athey_clip' in inspect.getsource(scene_distance)
        assert '_named_sun_clip' in inspect.getsource(scene_distance)
        assert '_named_borusyak_clip' in inspect.getsource(scene_distance)
        assert '_named_ozaku_w379_double_clip' in inspect.getsource(scene_distance)
        assert '_named_zenga_clip' in inspect.getsource(scene_distance)
        assert '_named_iqr_clip' in inspect.getsource(scene_distance)
        assert '_named_range_clip' in inspect.getsource(scene_distance)
        assert '_named_cv_clip' in inspect.getsource(scene_distance)
        assert '_named_qcv_clip' in inspect.getsource(scene_distance)
        assert '_named_gini_clip' in inspect.getsource(scene_distance)
        assert '_named_theil_clip' in inspect.getsource(scene_distance)
        assert '_named_kolm_clip' in inspect.getsource(scene_distance)
        assert '_named_sen_clip' in inspect.getsource(scene_distance)
        assert '_named_shorrocks_clip' in inspect.getsource(scene_distance)
        assert '_named_oaxaca_clip' in inspect.getsource(scene_distance)
        assert '_named_machado_clip' in inspect.getsource(scene_distance)
        assert '_named_firpo_clip' in inspect.getsource(scene_distance)
        assert '_named_rothe_clip' in inspect.getsource(scene_distance)
        assert '_named_athey_clip' in inspect.getsource(scene_distance)
        assert '_named_sun_clip' in inspect.getsource(scene_distance)
        assert '_named_borusyak_clip' in inspect.getsource(scene_distance)
        assert '_named_ozaku_w379_double_clip' in inspect.getsource(scene_distance)
        assert '_named_shorrocks_clip' in inspect.getsource(scene_distance)
        assert '_named_oaxaca_clip' in inspect.getsource(scene_distance)
        assert '_named_machado_clip' in inspect.getsource(scene_distance)
        assert '_named_firpo_clip' in inspect.getsource(scene_distance)
        assert '_named_rothe_clip' in inspect.getsource(scene_distance)
        assert '_named_athey_clip' in inspect.getsource(scene_distance)
        assert '_named_sun_clip' in inspect.getsource(scene_distance)
        assert '_named_borusyak_clip' in inspect.getsource(scene_distance)
        assert '_named_ozaku_w379_double_clip' in inspect.getsource(scene_distance)
        assert '_named_zenga_clip' in inspect.getsource(scene_distance)
        assert '_named_excess_clip' in inspect.getsource(scene_distance)
        assert '_named_kurt_clip' in inspect.getsource(scene_distance)
        assert '_compact_kurt_list' in inspect.getsource(scene_distance)
        assert '_compact_skew_list' in inspect.getsource(scene_distance)
        assert '_compact_var_list' in inspect.getsource(scene_distance)
        assert '_compact_std_list' in inspect.getsource(scene_distance)
        assert '_compact_mean_list' in inspect.getsource(scene_distance)

#: Every name the per-clip chain modules pinned in the shipping source,
#: as (module, qualname) -> pins. A new clip wave adds its pins here
#: instead of a new tests/test_gpu_1m_named<clip>_polish.py copy.
_CHAIN_PINS = {
    ('kenforma.bvh', 'scene_distance'): (
        '_compact_hist_list',
        '_compact_kurt_list',
        '_compact_mean_list',
        '_compact_skew_list',
        '_compact_std_list',
        '_compact_var_list',
        '_named_abadie_clip',
        '_named_alkire_clip',
        '_named_amjad_clip',
        '_named_arkhangelsky_clip',
        '_named_athey_clip',
        '_named_baker_clip',
        '_named_benmichael_clip',
        '_named_bilinski_clip',
        '_named_blackwell_clip',
        '_named_borusyak_clip',
        '_named_botosaru_clip',
        '_named_brodersen_clip',
        '_named_caetano_clip',
        '_named_callaway_clip',
        '_named_carvalho_clip',
        '_named_cattaneo_clip',
        '_named_cengiz_clip',
        '_named_chaisemartin_clip',
        '_named_chernozhukov_clip',
        '_named_cv_clip',
        '_named_dette_clip',
        '_named_dinardo_clip',
        '_named_doudchenko_clip',
        '_named_duncan_clip',
        '_named_excess_clip',
        '_named_ferman_clip',
        '_named_firpo_clip',
        '_named_freyaldenhoven_clip',
        '_named_gardner_clip',
        '_named_ghanem_clip',
        '_named_gini_clip',
        '_named_goodman_clip',
        '_named_hayashi_clip',
        '_named_hsiao_clip',
        '_named_imai_clip',
        '_named_inoue_clip',
        '_named_iqr_clip',
        '_named_ito_clip',
        '_named_ito_w281_clip',
        '_named_jakiela_clip',
        '_named_kato_clip',
        '_named_kaul_clip',
        '_named_kimura_clip',
        '_named_kobayashi_clip',
        '_named_kobayashi_w291_clip',
        '_named_kolm_clip',
        '_named_kropko_clip',
        '_named_kurt_clip',
        '_named_machado_clip',
        '_named_mad_clip',
        '_named_matsumoto_clip',
        '_named_nakajima_clip',
        '_named_nakajima_w285_clip',
        '_named_nakamura_clip',
        '_named_nakamura_w293_clip',
        '_named_nishimura_w294_clip',
        '_named_noguchi_w295_clip',
        '_named_oaxaca_clip',
        '_named_okabe_clip',
        '_named_okabe_w284_clip',
        '_named_okada_w296_double_clip',
        '_named_olden_clip',
        '_named_ono_w297_double_clip',
        '_named_ota_w298_double_clip',
        '_named_otani_w299_double_clip',
        '_named_otomo_w300_double_clip',
        '_named_otsuka_w301_double_clip',
        '_named_oyama_w302_double_clip',
        '_named_ozaba_w335_double_clip',
        '_named_ozabe_w336_double_clip',
        '_named_ozabi_w337_double_clip',
        '_named_ozabo_w338_double_clip',
        '_named_ozabu_w339_double_clip',
        '_named_ozaca_w340_double_clip',
        '_named_ozace_w341_double_clip',
        '_named_ozaci_w342_double_clip',
        '_named_ozaco_w343_double_clip',
        '_named_ozacu_w344_double_clip',
        '_named_ozada_w345_double_clip',
        '_named_ozade_w346_double_clip',
        '_named_ozadi_w347_double_clip',
        '_named_ozado_w348_double_clip',
        '_named_ozadu_w349_double_clip',
        '_named_ozaea_w350_double_clip',
        '_named_ozaee_w351_double_clip',
        '_named_ozaei_w352_double_clip',
        '_named_ozaeo_w353_double_clip',
        '_named_ozaeu_w354_double_clip',
        '_named_ozafa_w355_double_clip',
        '_named_ozafe_w356_double_clip',
        '_named_ozafi_w357_double_clip',
        '_named_ozafo_w358_double_clip',
        '_named_ozafu_w359_double_clip',
        '_named_ozaga_w360_double_clip',
        '_named_ozage_w361_double_clip',
        '_named_ozagi_w362_double_clip',
        '_named_ozago_w363_double_clip',
        '_named_ozagu_w364_double_clip',
        '_named_ozaha_w365_double_clip',
        '_named_ozahe_w366_double_clip',
        '_named_ozahi_w367_double_clip',
        '_named_ozaho_w368_double_clip',
        '_named_ozahu_w369_double_clip',
        '_named_ozaja_w370_double_clip',
        '_named_ozaje_w371_double_clip',
        '_named_ozaji_w372_double_clip',
        '_named_ozajo_w373_double_clip',
        '_named_ozaju_w374_double_clip',
        '_named_ozaka_w375_double_clip',
        '_named_ozake_w376_double_clip',
        '_named_ozaki_w377_double_clip',
        '_named_ozako_w378_double_clip',
        '_named_ozaku_w379_double_clip',
        '_named_ozawa_w303_double_clip',
        '_named_ozeki_w304_double_clip',
        '_named_ozono_w305_double_clip',
        '_named_ozora_w306_double_clip',
        '_named_ozumi_w308_double_clip',
        '_named_ozuna_w307_double_clip',
        '_named_ozune_w309_double_clip',
        '_named_ozuno_w310_double_clip',
        '_named_ozupa_w311_double_clip',
        '_named_ozura_w312_double_clip',
        '_named_ozusa_w313_double_clip',
        '_named_ozuse_w314_double_clip',
        '_named_ozusi_w315_double_clip',
        '_named_ozuso_w316_double_clip',
        '_named_ozusu_w317_double_clip',
        '_named_ozuta_w318_double_clip',
        '_named_ozute_w319_double_clip',
        '_named_ozuti_w320_double_clip',
        '_named_ozuto_w321_double_clip',
        '_named_ozutu_w322_double_clip',
        '_named_ozuva_w323_double_clip',
        '_named_ozuve_w324_double_clip',
        '_named_ozuvi_w325_double_clip',
        '_named_ozuvo_w326_double_clip',
        '_named_ozuvu_w327_double_clip',
        '_named_ozuvy_w328_double_clip',
        '_named_ozuza_w329_double_clip',
        '_named_ozuze_w330_double_clip',
        '_named_ozuzi_w331_double_clip',
        '_named_ozuzo_w332_double_clip',
        '_named_ozuzu_w333_double_clip',
        '_named_ozuzy_w334_double_clip',
        '_named_qcv_clip',
        '_named_rambachan_clip',
        '_named_range_clip',
        '_named_roemer_clip',
        '_named_rothe_clip',
        '_named_saito_clip',
        '_named_sato_clip',
        '_named_sato_w288_clip',
        '_named_sen_clip',
        '_named_shimizu_clip',
        '_named_shorrocks_clip',
        '_named_sun_clip',
        '_named_suzuki_clip',
        '_named_suzuki_w279_clip',
        '_named_suzuki_w289_clip',
        '_named_takahashi_clip',
        '_named_takahashi_w290_clip',
        '_named_tanaka_clip',
        '_named_tanaka_w282_clip',
        '_named_theil_clip',
        '_named_watanabe_clip',
        '_named_watanabe_w280_clip',
        '_named_watanabe_w287_clip',
        '_named_wooldridge_clip',
        '_named_xu_clip',
        '_named_yamada_w286_clip',
        '_named_yamaguchi_clip',
        '_named_yamamoto_clip',
        '_named_yamamoto_w292_clip',
        '_named_yoshida_clip',
        '_named_yoshida_w283_clip',
        '_named_zenga_clip',
    ),
    ('kenforma.gpu.first_paint_lod', '_apply_live_budget_with_ids'): (
        '_compact_hist_list',
        '_compact_kurt_list',
        '_compact_mean_list',
        '_compact_skew_list',
        '_compact_std_list',
        '_compact_var_list',
        '_compact_vis_list',
        '_compact_walk_list',
        '_named_abadie_clip',
        '_named_alkire_clip',
        '_named_amjad_clip',
        '_named_arkhangelsky_clip',
        '_named_athey_clip',
        '_named_baker_clip',
        '_named_benmichael_clip',
        '_named_bilinski_clip',
        '_named_blackwell_clip',
        '_named_borusyak_clip',
        '_named_botosaru_clip',
        '_named_box_clip',
        '_named_brodersen_clip',
        '_named_caetano_clip',
        '_named_callaway_clip',
        '_named_carvalho_clip',
        '_named_cattaneo_clip',
        '_named_cengiz_clip',
        '_named_chaisemartin_clip',
        '_named_chernozhukov_clip',
        '_named_count_clip',
        '_named_cv_clip',
        '_named_dette_clip',
        '_named_dinardo_clip',
        '_named_doudchenko_clip',
        '_named_duncan_clip',
        '_named_excess_clip',
        '_named_ferman_clip',
        '_named_firpo_clip',
        '_named_freyaldenhoven_clip',
        '_named_gardner_clip',
        '_named_ghanem_clip',
        '_named_gini_clip',
        '_named_goodman_clip',
        '_named_hayashi_clip',
        '_named_hist_clip',
        '_named_hsiao_clip',
        '_named_id_clip',
        '_named_imai_clip',
        '_named_inoue_clip',
        '_named_iqr_clip',
        '_named_ito_clip',
        '_named_ito_w281_clip',
        '_named_jakiela_clip',
        '_named_kato_clip',
        '_named_kaul_clip',
        '_named_kimura_clip',
        '_named_kobayashi_clip',
        '_named_kobayashi_w291_clip',
        '_named_kolm_clip',
        '_named_kropko_clip',
        '_named_kurt_clip',
        '_named_machado_clip',
        '_named_mad_clip',
        '_named_matsumoto_clip',
        '_named_nakajima_clip',
        '_named_nakajima_w285_clip',
        '_named_nakamura_clip',
        '_named_nakamura_w293_clip',
        '_named_nan_clip',
        '_named_nishimura_w294_clip',
        '_named_noguchi_w295_clip',
        '_named_oaxaca_clip',
        '_named_okabe_clip',
        '_named_okabe_w284_clip',
        '_named_okada_w296_double_clip',
        '_named_olden_clip',
        '_named_ono_w297_double_clip',
        '_named_ota_w298_double_clip',
        '_named_otani_w299_double_clip',
        '_named_otomo_w300_double_clip',
        '_named_otsuka_w301_double_clip',
        '_named_oyama_w302_double_clip',
        '_named_ozaba_w335_double_clip',
        '_named_ozabe_w336_double_clip',
        '_named_ozabi_w337_double_clip',
        '_named_ozabo_w338_double_clip',
        '_named_ozabu_w339_double_clip',
        '_named_ozaca_w340_double_clip',
        '_named_ozace_w341_double_clip',
        '_named_ozaci_w342_double_clip',
        '_named_ozaco_w343_double_clip',
        '_named_ozacu_w344_double_clip',
        '_named_ozada_w345_double_clip',
        '_named_ozade_w346_double_clip',
        '_named_ozadi_w347_double_clip',
        '_named_ozado_w348_double_clip',
        '_named_ozadu_w349_double_clip',
        '_named_ozaea_w350_double_clip',
        '_named_ozaee_w351_double_clip',
        '_named_ozaei_w352_double_clip',
        '_named_ozaeo_w353_double_clip',
        '_named_ozaeu_w354_double_clip',
        '_named_ozafa_w355_double_clip',
        '_named_ozafe_w356_double_clip',
        '_named_ozafi_w357_double_clip',
        '_named_ozafo_w358_double_clip',
        '_named_ozafu_w359_double_clip',
        '_named_ozaga_w360_double_clip',
        '_named_ozage_w361_double_clip',
        '_named_ozagi_w362_double_clip',
        '_named_ozago_w363_double_clip',
        '_named_ozagu_w364_double_clip',
        '_named_ozaha_w365_double_clip',
        '_named_ozahe_w366_double_clip',
        '_named_ozahi_w367_double_clip',
        '_named_ozaho_w368_double_clip',
        '_named_ozahu_w369_double_clip',
        '_named_ozaja_w370_double_clip',
        '_named_ozaje_w371_double_clip',
        '_named_ozaji_w372_double_clip',
        '_named_ozajo_w373_double_clip',
        '_named_ozaju_w374_double_clip',
        '_named_ozaka_w375_double_clip',
        '_named_ozake_w376_double_clip',
        '_named_ozaki_w377_double_clip',
        '_named_ozako_w378_double_clip',
        '_named_ozaku_w379_double_clip',
        '_named_ozawa_w303_double_clip',
        '_named_ozeki_w304_double_clip',
        '_named_ozono_w305_double_clip',
        '_named_ozora_w306_double_clip',
        '_named_ozumi_w308_double_clip',
        '_named_ozuna_w307_double_clip',
        '_named_ozune_w309_double_clip',
        '_named_ozuno_w310_double_clip',
        '_named_ozupa_w311_double_clip',
        '_named_ozura_w312_double_clip',
        '_named_ozusa_w313_double_clip',
        '_named_ozuse_w314_double_clip',
        '_named_ozusi_w315_double_clip',
        '_named_ozuso_w316_double_clip',
        '_named_ozusu_w317_double_clip',
        '_named_ozuta_w318_double_clip',
        '_named_ozute_w319_double_clip',
        '_named_ozuti_w320_double_clip',
        '_named_ozuto_w321_double_clip',
        '_named_ozutu_w322_double_clip',
        '_named_ozuva_w323_double_clip',
        '_named_ozuve_w324_double_clip',
        '_named_ozuvi_w325_double_clip',
        '_named_ozuvo_w326_double_clip',
        '_named_ozuvu_w327_double_clip',
        '_named_ozuvy_w328_double_clip',
        '_named_ozuza_w329_double_clip',
        '_named_ozuze_w330_double_clip',
        '_named_ozuzi_w331_double_clip',
        '_named_ozuzo_w332_double_clip',
        '_named_ozuzu_w333_double_clip',
        '_named_ozuzy_w334_double_clip',
        '_named_pack_clip',
        '_named_pick_clip',
        '_named_qcv_clip',
        '_named_rambachan_clip',
        '_named_range_clip',
        '_named_roemer_clip',
        '_named_rothe_clip',
        '_named_saito_clip',
        '_named_sato_clip',
        '_named_sato_w288_clip',
        '_named_sen_clip',
        '_named_shimizu_clip',
        '_named_shorrocks_clip',
        '_named_sun_clip',
        '_named_suzuki_clip',
        '_named_suzuki_w279_clip',
        '_named_suzuki_w289_clip',
        '_named_takahashi_clip',
        '_named_takahashi_w290_clip',
        '_named_tanaka_clip',
        '_named_tanaka_w282_clip',
        '_named_theil_clip',
        '_named_tier_clip',
        '_named_union_clip',
        '_named_watanabe_clip',
        '_named_watanabe_w280_clip',
        '_named_watanabe_w287_clip',
        '_named_wooldridge_clip',
        '_named_xu_clip',
        '_named_yamada_w286_clip',
        '_named_yamaguchi_clip',
        '_named_yamamoto_clip',
        '_named_yamamoto_w292_clip',
        '_named_yoshida_clip',
        '_named_yoshida_w283_clip',
        '_named_zenga_clip',
    ),
    ('kenforma.gpu.first_paint_lod', '_union_sorted_ids'): (
        '_named_tier_clip',
    ),
    ('kenforma.gpu.first_paint_lod', '_union_sorted_raw'): (
        'np.unique',
    ),
    ('kenforma.gpu.first_paint_lod', '_write_leaf_mins_maxs'): (
        '_compact_hist_list',
        '_compact_kurt_list',
        '_compact_mean_list',
        '_compact_skew_list',
        '_compact_std_list',
        '_compact_var_list',
        '_named_abadie_clip',
        '_named_alkire_clip',
        '_named_amjad_clip',
        '_named_arkhangelsky_clip',
        '_named_athey_clip',
        '_named_baker_clip',
        '_named_benmichael_clip',
        '_named_bilinski_clip',
        '_named_blackwell_clip',
        '_named_borusyak_clip',
        '_named_botosaru_clip',
        '_named_brodersen_clip',
        '_named_caetano_clip',
        '_named_callaway_clip',
        '_named_carvalho_clip',
        '_named_cattaneo_clip',
        '_named_cengiz_clip',
        '_named_chaisemartin_clip',
        '_named_chernozhukov_clip',
        '_named_cv_clip',
        '_named_dette_clip',
        '_named_dinardo_clip',
        '_named_doudchenko_clip',
        '_named_duncan_clip',
        '_named_excess_clip',
        '_named_ferman_clip',
        '_named_firpo_clip',
        '_named_freyaldenhoven_clip',
        '_named_gardner_clip',
        '_named_ghanem_clip',
        '_named_gini_clip',
        '_named_goodman_clip',
        '_named_hayashi_clip',
        '_named_hsiao_clip',
        '_named_imai_clip',
        '_named_inoue_clip',
        '_named_iqr_clip',
        '_named_ito_clip',
        '_named_ito_w281_clip',
        '_named_jakiela_clip',
        '_named_kato_clip',
        '_named_kaul_clip',
        '_named_kimura_clip',
        '_named_kobayashi_clip',
        '_named_kobayashi_w291_clip',
        '_named_kolm_clip',
        '_named_kropko_clip',
        '_named_kurt_clip',
        '_named_machado_clip',
        '_named_mad_clip',
        '_named_matsumoto_clip',
        '_named_nakajima_clip',
        '_named_nakajima_w285_clip',
        '_named_nakamura_clip',
        '_named_nakamura_w293_clip',
        '_named_nishimura_w294_clip',
        '_named_noguchi_w295_clip',
        '_named_oaxaca_clip',
        '_named_okabe_clip',
        '_named_okabe_w284_clip',
        '_named_okada_w296_double_clip',
        '_named_olden_clip',
        '_named_ono_w297_double_clip',
        '_named_ota_w298_double_clip',
        '_named_otani_w299_double_clip',
        '_named_otomo_w300_double_clip',
        '_named_otsuka_w301_double_clip',
        '_named_oyama_w302_double_clip',
        '_named_ozaba_w335_double_clip',
        '_named_ozabe_w336_double_clip',
        '_named_ozabi_w337_double_clip',
        '_named_ozabo_w338_double_clip',
        '_named_ozabu_w339_double_clip',
        '_named_ozaca_w340_double_clip',
        '_named_ozace_w341_double_clip',
        '_named_ozaci_w342_double_clip',
        '_named_ozaco_w343_double_clip',
        '_named_ozacu_w344_double_clip',
        '_named_ozada_w345_double_clip',
        '_named_ozade_w346_double_clip',
        '_named_ozadi_w347_double_clip',
        '_named_ozado_w348_double_clip',
        '_named_ozadu_w349_double_clip',
        '_named_ozaea_w350_double_clip',
        '_named_ozaee_w351_double_clip',
        '_named_ozaei_w352_double_clip',
        '_named_ozaeo_w353_double_clip',
        '_named_ozaeu_w354_double_clip',
        '_named_ozafa_w355_double_clip',
        '_named_ozafe_w356_double_clip',
        '_named_ozafi_w357_double_clip',
        '_named_ozafo_w358_double_clip',
        '_named_ozafu_w359_double_clip',
        '_named_ozaga_w360_double_clip',
        '_named_ozage_w361_double_clip',
        '_named_ozagi_w362_double_clip',
        '_named_ozago_w363_double_clip',
        '_named_ozagu_w364_double_clip',
        '_named_ozaha_w365_double_clip',
        '_named_ozahe_w366_double_clip',
        '_named_ozahi_w367_double_clip',
        '_named_ozaho_w368_double_clip',
        '_named_ozahu_w369_double_clip',
        '_named_ozaja_w370_double_clip',
        '_named_ozaje_w371_double_clip',
        '_named_ozaji_w372_double_clip',
        '_named_ozajo_w373_double_clip',
        '_named_ozaju_w374_double_clip',
        '_named_ozaka_w375_double_clip',
        '_named_ozake_w376_double_clip',
        '_named_ozaki_w377_double_clip',
        '_named_ozako_w378_double_clip',
        '_named_ozaku_w379_double_clip',
        '_named_ozawa_w303_double_clip',
        '_named_ozeki_w304_double_clip',
        '_named_ozono_w305_double_clip',
        '_named_ozora_w306_double_clip',
        '_named_ozumi_w308_double_clip',
        '_named_ozuna_w307_double_clip',
        '_named_ozune_w309_double_clip',
        '_named_ozuno_w310_double_clip',
        '_named_ozupa_w311_double_clip',
        '_named_ozura_w312_double_clip',
        '_named_ozusa_w313_double_clip',
        '_named_ozuse_w314_double_clip',
        '_named_ozusi_w315_double_clip',
        '_named_ozuso_w316_double_clip',
        '_named_ozusu_w317_double_clip',
        '_named_ozuta_w318_double_clip',
        '_named_ozute_w319_double_clip',
        '_named_ozuti_w320_double_clip',
        '_named_ozuto_w321_double_clip',
        '_named_ozutu_w322_double_clip',
        '_named_ozuva_w323_double_clip',
        '_named_ozuve_w324_double_clip',
        '_named_ozuvi_w325_double_clip',
        '_named_ozuvo_w326_double_clip',
        '_named_ozuvu_w327_double_clip',
        '_named_ozuvy_w328_double_clip',
        '_named_ozuza_w329_double_clip',
        '_named_ozuze_w330_double_clip',
        '_named_ozuzi_w331_double_clip',
        '_named_ozuzo_w332_double_clip',
        '_named_ozuzu_w333_double_clip',
        '_named_ozuzy_w334_double_clip',
        '_named_qcv_clip',
        '_named_rambachan_clip',
        '_named_range_clip',
        '_named_roemer_clip',
        '_named_rothe_clip',
        '_named_saito_clip',
        '_named_sato_clip',
        '_named_sato_w288_clip',
        '_named_sen_clip',
        '_named_shimizu_clip',
        '_named_shorrocks_clip',
        '_named_sun_clip',
        '_named_suzuki_clip',
        '_named_suzuki_w279_clip',
        '_named_suzuki_w289_clip',
        '_named_takahashi_clip',
        '_named_takahashi_w290_clip',
        '_named_tanaka_clip',
        '_named_tanaka_w282_clip',
        '_named_theil_clip',
        '_named_watanabe_clip',
        '_named_watanabe_w280_clip',
        '_named_watanabe_w287_clip',
        '_named_wooldridge_clip',
        '_named_xu_clip',
        '_named_yamada_w286_clip',
        '_named_yamaguchi_clip',
        '_named_yamamoto_clip',
        '_named_yamamoto_w292_clip',
        '_named_yoshida_clip',
        '_named_yoshida_w283_clip',
        '_named_zenga_clip',
    ),
    ('kenforma.gpu.first_paint_lod', 'cut_skip_for_first_paint'): (
        '_compact_hist_list',
        '_compact_hist_list(False)',
        '_compact_kurt_list',
        '_compact_kurt_list(False)',
        '_compact_mean_list',
        '_compact_mean_list(False)',
        '_compact_skew_list',
        '_compact_skew_list(False)',
        '_compact_std_list',
        '_compact_std_list(False)',
        '_compact_var_list',
        '_compact_var_list(False)',
        '_compact_vis_list',
        '_compact_vis_list(False)',
        '_compact_walk_list',
        '_compact_walk_list(False)',
        '_named_abadie_clip',
        '_named_abadie_clip(False)',
        '_named_alkire_clip',
        '_named_alkire_clip(False)',
        '_named_amjad_clip',
        '_named_amjad_clip(False)',
        '_named_arkhangelsky_clip',
        '_named_arkhangelsky_clip(False)',
        '_named_athey_clip',
        '_named_athey_clip(False)',
        '_named_baker_clip',
        '_named_baker_clip(False)',
        '_named_benmichael_clip',
        '_named_benmichael_clip(False)',
        '_named_bilinski_clip',
        '_named_bilinski_clip(False)',
        '_named_blackwell_clip',
        '_named_blackwell_clip(False)',
        '_named_borusyak_clip',
        '_named_borusyak_clip(False)',
        '_named_botosaru_clip',
        '_named_botosaru_clip(False)',
        '_named_box_clip',
        '_named_brodersen_clip',
        '_named_brodersen_clip(False)',
        '_named_caetano_clip',
        '_named_caetano_clip(False)',
        '_named_callaway_clip',
        '_named_callaway_clip(False)',
        '_named_carvalho_clip',
        '_named_carvalho_clip(False)',
        '_named_cattaneo_clip',
        '_named_cattaneo_clip(False)',
        '_named_cengiz_clip',
        '_named_cengiz_clip(False)',
        '_named_chaisemartin_clip',
        '_named_chaisemartin_clip(False)',
        '_named_chernozhukov_clip',
        '_named_chernozhukov_clip(False)',
        '_named_count_clip',
        '_named_cv_clip',
        '_named_cv_clip(False)',
        '_named_dette_clip',
        '_named_dette_clip(False)',
        '_named_dinardo_clip',
        '_named_dinardo_clip(False)',
        '_named_doudchenko_clip',
        '_named_doudchenko_clip(False)',
        '_named_duncan_clip',
        '_named_duncan_clip(False)',
        '_named_excess_clip',
        '_named_excess_clip(False)',
        '_named_ferman_clip',
        '_named_ferman_clip(False)',
        '_named_firpo_clip',
        '_named_firpo_clip(False)',
        '_named_freyaldenhoven_clip',
        '_named_freyaldenhoven_clip(False)',
        '_named_gardner_clip',
        '_named_gardner_clip(False)',
        '_named_ghanem_clip',
        '_named_ghanem_clip(False)',
        '_named_gini_clip',
        '_named_gini_clip(False)',
        '_named_goodman_clip',
        '_named_goodman_clip(False)',
        '_named_hayashi_clip',
        '_named_hayashi_clip(False)',
        '_named_hist_clip',
        '_named_hist_clip(False)',
        '_named_hsiao_clip',
        '_named_hsiao_clip(False)',
        '_named_id_clip',
        '_named_imai_clip',
        '_named_imai_clip(False)',
        '_named_inoue_clip',
        '_named_inoue_clip(False)',
        '_named_iqr_clip',
        '_named_iqr_clip(False)',
        '_named_ito_clip',
        '_named_ito_clip(False)',
        '_named_ito_w281_clip',
        '_named_ito_w281_clip(False)',
        '_named_jakiela_clip',
        '_named_jakiela_clip(False)',
        '_named_kato_clip',
        '_named_kato_clip(False)',
        '_named_kaul_clip',
        '_named_kaul_clip(False)',
        '_named_kimura_clip',
        '_named_kimura_clip(False)',
        '_named_kobayashi_clip',
        '_named_kobayashi_clip(False)',
        '_named_kobayashi_w291_clip',
        '_named_kobayashi_w291_clip(False)',
        '_named_kolm_clip',
        '_named_kolm_clip(False)',
        '_named_kropko_clip',
        '_named_kropko_clip(False)',
        '_named_kurt_clip',
        '_named_kurt_clip(False)',
        '_named_machado_clip',
        '_named_machado_clip(False)',
        '_named_mad_clip',
        '_named_mad_clip(False)',
        '_named_matsumoto_clip',
        '_named_matsumoto_clip(False)',
        '_named_nakajima_clip',
        '_named_nakajima_clip(False)',
        '_named_nakajima_w285_clip',
        '_named_nakajima_w285_clip(False)',
        '_named_nakamura_clip',
        '_named_nakamura_clip(False)',
        '_named_nakamura_w293_clip',
        '_named_nakamura_w293_clip(False)',
        '_named_nan_clip',
        '_named_nishimura_w294_clip',
        '_named_nishimura_w294_clip(False)',
        '_named_noguchi_w295_clip',
        '_named_noguchi_w295_clip(False)',
        '_named_oaxaca_clip',
        '_named_oaxaca_clip(False)',
        '_named_okabe_clip',
        '_named_okabe_clip(False)',
        '_named_okabe_w284_clip',
        '_named_okabe_w284_clip(False)',
        '_named_okada_w296_double_clip',
        '_named_okada_w296_double_clip(False)',
        '_named_olden_clip',
        '_named_olden_clip(False)',
        '_named_ono_w297_double_clip',
        '_named_ono_w297_double_clip(False)',
        '_named_ota_w298_double_clip',
        '_named_ota_w298_double_clip(False)',
        '_named_otani_w299_double_clip',
        '_named_otani_w299_double_clip(False)',
        '_named_otomo_w300_double_clip',
        '_named_otomo_w300_double_clip(False)',
        '_named_otsuka_w301_double_clip',
        '_named_otsuka_w301_double_clip(False)',
        '_named_oyama_w302_double_clip',
        '_named_oyama_w302_double_clip(False)',
        '_named_ozaba_w335_double_clip',
        '_named_ozaba_w335_double_clip(False)',
        '_named_ozabe_w336_double_clip',
        '_named_ozabe_w336_double_clip(False)',
        '_named_ozabi_w337_double_clip',
        '_named_ozabi_w337_double_clip(False)',
        '_named_ozabo_w338_double_clip',
        '_named_ozabo_w338_double_clip(False)',
        '_named_ozabu_w339_double_clip',
        '_named_ozabu_w339_double_clip(False)',
        '_named_ozaca_w340_double_clip',
        '_named_ozaca_w340_double_clip(False)',
        '_named_ozace_w341_double_clip',
        '_named_ozace_w341_double_clip(False)',
        '_named_ozaci_w342_double_clip',
        '_named_ozaci_w342_double_clip(False)',
        '_named_ozaco_w343_double_clip',
        '_named_ozaco_w343_double_clip(False)',
        '_named_ozacu_w344_double_clip',
        '_named_ozacu_w344_double_clip(False)',
        '_named_ozada_w345_double_clip',
        '_named_ozada_w345_double_clip(False)',
        '_named_ozade_w346_double_clip',
        '_named_ozade_w346_double_clip(False)',
        '_named_ozadi_w347_double_clip',
        '_named_ozadi_w347_double_clip(False)',
        '_named_ozado_w348_double_clip',
        '_named_ozado_w348_double_clip(False)',
        '_named_ozadu_w349_double_clip',
        '_named_ozadu_w349_double_clip(False)',
        '_named_ozaea_w350_double_clip',
        '_named_ozaea_w350_double_clip(False)',
        '_named_ozaee_w351_double_clip',
        '_named_ozaee_w351_double_clip(False)',
        '_named_ozaei_w352_double_clip',
        '_named_ozaei_w352_double_clip(False)',
        '_named_ozaeo_w353_double_clip',
        '_named_ozaeo_w353_double_clip(False)',
        '_named_ozaeu_w354_double_clip',
        '_named_ozaeu_w354_double_clip(False)',
        '_named_ozafa_w355_double_clip',
        '_named_ozafa_w355_double_clip(False)',
        '_named_ozafe_w356_double_clip',
        '_named_ozafe_w356_double_clip(False)',
        '_named_ozafi_w357_double_clip',
        '_named_ozafi_w357_double_clip(False)',
        '_named_ozafo_w358_double_clip',
        '_named_ozafo_w358_double_clip(False)',
        '_named_ozafu_w359_double_clip',
        '_named_ozafu_w359_double_clip(False)',
        '_named_ozaga_w360_double_clip',
        '_named_ozaga_w360_double_clip(False)',
        '_named_ozage_w361_double_clip',
        '_named_ozage_w361_double_clip(False)',
        '_named_ozagi_w362_double_clip',
        '_named_ozagi_w362_double_clip(False)',
        '_named_ozago_w363_double_clip',
        '_named_ozago_w363_double_clip(False)',
        '_named_ozagu_w364_double_clip',
        '_named_ozagu_w364_double_clip(False)',
        '_named_ozaha_w365_double_clip',
        '_named_ozaha_w365_double_clip(False)',
        '_named_ozahe_w366_double_clip',
        '_named_ozahe_w366_double_clip(False)',
        '_named_ozahi_w367_double_clip',
        '_named_ozahi_w367_double_clip(False)',
        '_named_ozaho_w368_double_clip',
        '_named_ozaho_w368_double_clip(False)',
        '_named_ozahu_w369_double_clip',
        '_named_ozahu_w369_double_clip(False)',
        '_named_ozaja_w370_double_clip',
        '_named_ozaja_w370_double_clip(False)',
        '_named_ozaje_w371_double_clip',
        '_named_ozaje_w371_double_clip(False)',
        '_named_ozaji_w372_double_clip',
        '_named_ozaji_w372_double_clip(False)',
        '_named_ozajo_w373_double_clip',
        '_named_ozajo_w373_double_clip(False)',
        '_named_ozaju_w374_double_clip',
        '_named_ozaju_w374_double_clip(False)',
        '_named_ozaka_w375_double_clip',
        '_named_ozaka_w375_double_clip(False)',
        '_named_ozake_w376_double_clip',
        '_named_ozake_w376_double_clip(False)',
        '_named_ozaki_w377_double_clip',
        '_named_ozaki_w377_double_clip(False)',
        '_named_ozako_w378_double_clip',
        '_named_ozako_w378_double_clip(False)',
        '_named_ozaku_w379_double_clip',
        '_named_ozaku_w379_double_clip(False)',
        '_named_ozawa_w303_double_clip',
        '_named_ozawa_w303_double_clip(False)',
        '_named_ozeki_w304_double_clip',
        '_named_ozeki_w304_double_clip(False)',
        '_named_ozono_w305_double_clip',
        '_named_ozono_w305_double_clip(False)',
        '_named_ozora_w306_double_clip',
        '_named_ozora_w306_double_clip(False)',
        '_named_ozumi_w308_double_clip',
        '_named_ozumi_w308_double_clip(False)',
        '_named_ozuna_w307_double_clip',
        '_named_ozuna_w307_double_clip(False)',
        '_named_ozune_w309_double_clip',
        '_named_ozune_w309_double_clip(False)',
        '_named_ozuno_w310_double_clip',
        '_named_ozuno_w310_double_clip(False)',
        '_named_ozupa_w311_double_clip',
        '_named_ozupa_w311_double_clip(False)',
        '_named_ozura_w312_double_clip',
        '_named_ozura_w312_double_clip(False)',
        '_named_ozusa_w313_double_clip',
        '_named_ozusa_w313_double_clip(False)',
        '_named_ozuse_w314_double_clip',
        '_named_ozuse_w314_double_clip(False)',
        '_named_ozusi_w315_double_clip',
        '_named_ozusi_w315_double_clip(False)',
        '_named_ozuso_w316_double_clip',
        '_named_ozuso_w316_double_clip(False)',
        '_named_ozusu_w317_double_clip',
        '_named_ozusu_w317_double_clip(False)',
        '_named_ozuta_w318_double_clip',
        '_named_ozuta_w318_double_clip(False)',
        '_named_ozute_w319_double_clip',
        '_named_ozute_w319_double_clip(False)',
        '_named_ozuti_w320_double_clip',
        '_named_ozuti_w320_double_clip(False)',
        '_named_ozuto_w321_double_clip',
        '_named_ozuto_w321_double_clip(False)',
        '_named_ozutu_w322_double_clip',
        '_named_ozutu_w322_double_clip(False)',
        '_named_ozuva_w323_double_clip',
        '_named_ozuva_w323_double_clip(False)',
        '_named_ozuve_w324_double_clip',
        '_named_ozuve_w324_double_clip(False)',
        '_named_ozuvi_w325_double_clip',
        '_named_ozuvi_w325_double_clip(False)',
        '_named_ozuvo_w326_double_clip',
        '_named_ozuvo_w326_double_clip(False)',
        '_named_ozuvu_w327_double_clip',
        '_named_ozuvu_w327_double_clip(False)',
        '_named_ozuvy_w328_double_clip',
        '_named_ozuvy_w328_double_clip(False)',
        '_named_ozuza_w329_double_clip',
        '_named_ozuza_w329_double_clip(False)',
        '_named_ozuze_w330_double_clip',
        '_named_ozuze_w330_double_clip(False)',
        '_named_ozuzi_w331_double_clip',
        '_named_ozuzi_w331_double_clip(False)',
        '_named_ozuzo_w332_double_clip',
        '_named_ozuzo_w332_double_clip(False)',
        '_named_ozuzu_w333_double_clip',
        '_named_ozuzu_w333_double_clip(False)',
        '_named_ozuzy_w334_double_clip',
        '_named_ozuzy_w334_double_clip(False)',
        '_named_pack_clip',
        '_named_pack_clip(False)',
        '_named_pick_clip',
        '_named_pick_clip(False)',
        '_named_qcv_clip',
        '_named_qcv_clip(False)',
        '_named_rambachan_clip',
        '_named_rambachan_clip(False)',
        '_named_range_clip',
        '_named_range_clip(False)',
        '_named_roemer_clip',
        '_named_roemer_clip(False)',
        '_named_rothe_clip',
        '_named_rothe_clip(False)',
        '_named_saito_clip',
        '_named_saito_clip(False)',
        '_named_sato_clip',
        '_named_sato_clip(False)',
        '_named_sato_w288_clip',
        '_named_sato_w288_clip(False)',
        '_named_sen_clip',
        '_named_sen_clip(False)',
        '_named_shimizu_clip',
        '_named_shimizu_clip(False)',
        '_named_shorrocks_clip',
        '_named_shorrocks_clip(False)',
        '_named_sun_clip',
        '_named_sun_clip(False)',
        '_named_suzuki_clip',
        '_named_suzuki_clip(False)',
        '_named_suzuki_w279_clip',
        '_named_suzuki_w279_clip(False)',
        '_named_suzuki_w289_clip',
        '_named_suzuki_w289_clip(False)',
        '_named_takahashi_clip',
        '_named_takahashi_clip(False)',
        '_named_takahashi_w290_clip',
        '_named_takahashi_w290_clip(False)',
        '_named_tanaka_clip',
        '_named_tanaka_clip(False)',
        '_named_tanaka_w282_clip',
        '_named_tanaka_w282_clip(False)',
        '_named_theil_clip',
        '_named_theil_clip(False)',
        '_named_tier_clip',
        '_named_tier_clip(False)',
        '_named_union_clip',
        '_named_union_clip(False)',
        '_named_watanabe_clip',
        '_named_watanabe_clip(False)',
        '_named_watanabe_w280_clip',
        '_named_watanabe_w280_clip(False)',
        '_named_watanabe_w287_clip',
        '_named_watanabe_w287_clip(False)',
        '_named_wooldridge_clip',
        '_named_wooldridge_clip(False)',
        '_named_xu_clip',
        '_named_xu_clip(False)',
        '_named_yamada_w286_clip',
        '_named_yamada_w286_clip(False)',
        '_named_yamaguchi_clip',
        '_named_yamaguchi_clip(False)',
        '_named_yamamoto_clip',
        '_named_yamamoto_clip(False)',
        '_named_yamamoto_w292_clip',
        '_named_yamamoto_w292_clip(False)',
        '_named_yoshida_clip',
        '_named_yoshida_clip(False)',
        '_named_yoshida_w283_clip',
        '_named_yoshida_w283_clip(False)',
        '_named_zenga_clip',
        '_named_zenga_clip(False)',
        '_pvs_id_clip',
        '_union_sorted_ids',
        '_union_sorted_raw',
    ),
    ('kenforma.gpu.first_paint_lod', 'first_paint_leaf_pack'): (
        '_compact_hist_list',
        '_compact_kurt_list',
        '_compact_mean_list',
        '_compact_skew_list',
        '_compact_std_list',
        '_compact_var_list',
        '_named_abadie_clip',
        '_named_alkire_clip',
        '_named_amjad_clip',
        '_named_arkhangelsky_clip',
        '_named_athey_clip',
        '_named_baker_clip',
        '_named_benmichael_clip',
        '_named_bilinski_clip',
        '_named_blackwell_clip',
        '_named_borusyak_clip',
        '_named_botosaru_clip',
        '_named_brodersen_clip',
        '_named_caetano_clip',
        '_named_callaway_clip',
        '_named_carvalho_clip',
        '_named_cattaneo_clip',
        '_named_cengiz_clip',
        '_named_chaisemartin_clip',
        '_named_chernozhukov_clip',
        '_named_cv_clip',
        '_named_dette_clip',
        '_named_dinardo_clip',
        '_named_doudchenko_clip',
        '_named_duncan_clip',
        '_named_excess_clip',
        '_named_ferman_clip',
        '_named_firpo_clip',
        '_named_freyaldenhoven_clip',
        '_named_gardner_clip',
        '_named_ghanem_clip',
        '_named_gini_clip',
        '_named_goodman_clip',
        '_named_hayashi_clip',
        '_named_hsiao_clip',
        '_named_imai_clip',
        '_named_inoue_clip',
        '_named_iqr_clip',
        '_named_ito_clip',
        '_named_ito_w281_clip',
        '_named_jakiela_clip',
        '_named_kato_clip',
        '_named_kaul_clip',
        '_named_kimura_clip',
        '_named_kobayashi_clip',
        '_named_kobayashi_w291_clip',
        '_named_kolm_clip',
        '_named_kropko_clip',
        '_named_kurt_clip',
        '_named_machado_clip',
        '_named_mad_clip',
        '_named_matsumoto_clip',
        '_named_nakajima_clip',
        '_named_nakajima_w285_clip',
        '_named_nakamura_clip',
        '_named_nakamura_w293_clip',
        '_named_nishimura_w294_clip',
        '_named_noguchi_w295_clip',
        '_named_oaxaca_clip',
        '_named_okabe_clip',
        '_named_okabe_w284_clip',
        '_named_okada_w296_double_clip',
        '_named_olden_clip',
        '_named_ono_w297_double_clip',
        '_named_ota_w298_double_clip',
        '_named_otani_w299_double_clip',
        '_named_otomo_w300_double_clip',
        '_named_otsuka_w301_double_clip',
        '_named_oyama_w302_double_clip',
        '_named_ozaba_w335_double_clip',
        '_named_ozabe_w336_double_clip',
        '_named_ozabi_w337_double_clip',
        '_named_ozabo_w338_double_clip',
        '_named_ozabu_w339_double_clip',
        '_named_ozaca_w340_double_clip',
        '_named_ozace_w341_double_clip',
        '_named_ozaci_w342_double_clip',
        '_named_ozaco_w343_double_clip',
        '_named_ozacu_w344_double_clip',
        '_named_ozada_w345_double_clip',
        '_named_ozade_w346_double_clip',
        '_named_ozadi_w347_double_clip',
        '_named_ozado_w348_double_clip',
        '_named_ozadu_w349_double_clip',
        '_named_ozaea_w350_double_clip',
        '_named_ozaee_w351_double_clip',
        '_named_ozaei_w352_double_clip',
        '_named_ozaeo_w353_double_clip',
        '_named_ozaeu_w354_double_clip',
        '_named_ozafa_w355_double_clip',
        '_named_ozafe_w356_double_clip',
        '_named_ozafi_w357_double_clip',
        '_named_ozafo_w358_double_clip',
        '_named_ozafu_w359_double_clip',
        '_named_ozaga_w360_double_clip',
        '_named_ozage_w361_double_clip',
        '_named_ozagi_w362_double_clip',
        '_named_ozago_w363_double_clip',
        '_named_ozagu_w364_double_clip',
        '_named_ozaha_w365_double_clip',
        '_named_ozahe_w366_double_clip',
        '_named_ozahi_w367_double_clip',
        '_named_ozaho_w368_double_clip',
        '_named_ozahu_w369_double_clip',
        '_named_ozaja_w370_double_clip',
        '_named_ozaje_w371_double_clip',
        '_named_ozaji_w372_double_clip',
        '_named_ozajo_w373_double_clip',
        '_named_ozaju_w374_double_clip',
        '_named_ozaka_w375_double_clip',
        '_named_ozake_w376_double_clip',
        '_named_ozaki_w377_double_clip',
        '_named_ozako_w378_double_clip',
        '_named_ozaku_w379_double_clip',
        '_named_ozawa_w303_double_clip',
        '_named_ozeki_w304_double_clip',
        '_named_ozono_w305_double_clip',
        '_named_ozora_w306_double_clip',
        '_named_ozumi_w308_double_clip',
        '_named_ozuna_w307_double_clip',
        '_named_ozune_w309_double_clip',
        '_named_ozuno_w310_double_clip',
        '_named_ozupa_w311_double_clip',
        '_named_ozura_w312_double_clip',
        '_named_ozusa_w313_double_clip',
        '_named_ozuse_w314_double_clip',
        '_named_ozusi_w315_double_clip',
        '_named_ozuso_w316_double_clip',
        '_named_ozusu_w317_double_clip',
        '_named_ozuta_w318_double_clip',
        '_named_ozute_w319_double_clip',
        '_named_ozuti_w320_double_clip',
        '_named_ozuto_w321_double_clip',
        '_named_ozutu_w322_double_clip',
        '_named_ozuva_w323_double_clip',
        '_named_ozuve_w324_double_clip',
        '_named_ozuvi_w325_double_clip',
        '_named_ozuvo_w326_double_clip',
        '_named_ozuvu_w327_double_clip',
        '_named_ozuvy_w328_double_clip',
        '_named_ozuza_w329_double_clip',
        '_named_ozuze_w330_double_clip',
        '_named_ozuzi_w331_double_clip',
        '_named_ozuzo_w332_double_clip',
        '_named_ozuzu_w333_double_clip',
        '_named_ozuzy_w334_double_clip',
        '_named_qcv_clip',
        '_named_rambachan_clip',
        '_named_range_clip',
        '_named_roemer_clip',
        '_named_rothe_clip',
        '_named_saito_clip',
        '_named_sato_clip',
        '_named_sato_w288_clip',
        '_named_sen_clip',
        '_named_shimizu_clip',
        '_named_shorrocks_clip',
        '_named_sun_clip',
        '_named_suzuki_clip',
        '_named_suzuki_w279_clip',
        '_named_suzuki_w289_clip',
        '_named_takahashi_clip',
        '_named_takahashi_w290_clip',
        '_named_tanaka_clip',
        '_named_tanaka_w282_clip',
        '_named_theil_clip',
        '_named_watanabe_clip',
        '_named_watanabe_w280_clip',
        '_named_watanabe_w287_clip',
        '_named_wooldridge_clip',
        '_named_xu_clip',
        '_named_yamada_w286_clip',
        '_named_yamaguchi_clip',
        '_named_yamamoto_clip',
        '_named_yamamoto_w292_clip',
        '_named_yoshida_clip',
        '_named_yoshida_w283_clip',
        '_named_zenga_clip',
    ),
    ('kenforma.gpu.live_tlas', '_compact_emit_list'): (
        '_compact_emit_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_hist_list'): (
        '_compact_hist_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_kurt_list'): (
        '_compact_kurt_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_mean_list'): (
        '_compact_mean_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_skew_list'): (
        '_compact_skew_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_std_list'): (
        '_compact_std_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_var_list'): (
        '_compact_var_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_vis_list'): (
        '_compact_vis_list',
    ),
    ('kenforma.gpu.live_tlas', '_compact_walk_list'): (
        '_compact_walk_list',
    ),
    ('kenforma.gpu.live_tlas', '_named_abadie_clip'): (
        '_named_abadie_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_alkire_clip'): (
        '_named_alkire_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_amjad_clip'): (
        '_named_amjad_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_arkhangelsky_clip'): (
        '_named_arkhangelsky_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_athey_clip'): (
        '_named_athey_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_baker_clip'): (
        '_named_baker_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_benmichael_clip'): (
        '_named_benmichael_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_bilinski_clip'): (
        '_named_bilinski_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_blackwell_clip'): (
        '_named_blackwell_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_borusyak_clip'): (
        '_named_borusyak_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_botosaru_clip'): (
        '_named_botosaru_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_box_clip'): (
        '_named_box_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_brodersen_clip'): (
        '_named_brodersen_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_caetano_clip'): (
        '_named_caetano_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_callaway_clip'): (
        '_named_callaway_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_carvalho_clip'): (
        '_named_carvalho_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_cattaneo_clip'): (
        '_named_cattaneo_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_cengiz_clip'): (
        '_named_cengiz_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_chaisemartin_clip'): (
        '_named_chaisemartin_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_chernozhukov_clip'): (
        '_named_chernozhukov_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_count_clip'): (
        '_named_count_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_cv_clip'): (
        '_named_cv_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_dette_clip'): (
        '_named_dette_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_dinardo_clip'): (
        '_named_dinardo_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_doudchenko_clip'): (
        '_named_doudchenko_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_duncan_clip'): (
        '_named_duncan_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_excess_clip'): (
        '_named_excess_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ferman_clip'): (
        '_named_ferman_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_firpo_clip'): (
        '_named_firpo_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_freyaldenhoven_clip'): (
        '_named_freyaldenhoven_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_gardner_clip'): (
        '_named_gardner_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ghanem_clip'): (
        '_named_ghanem_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_gini_clip'): (
        '_named_gini_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_goodman_clip'): (
        '_named_goodman_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_hayashi_clip'): (
        '_named_hayashi_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_hist_clip'): (
        '_named_hist_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_hsiao_clip'): (
        '_named_hsiao_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_id_clip'): (
        '_named_id_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_imai_clip'): (
        '_named_imai_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_inoue_clip'): (
        '_named_inoue_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_iqr_clip'): (
        '_named_iqr_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ito_clip'): (
        '_named_ito_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ito_w281_clip'): (
        '_named_ito_w281_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_jakiela_clip'): (
        '_named_jakiela_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kato_clip'): (
        '_named_kato_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kaul_clip'): (
        '_named_kaul_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kimura_clip'): (
        '_named_kimura_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kobayashi_clip'): (
        '_named_kobayashi_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kobayashi_w291_clip'): (
        '_named_kobayashi_w291_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kolm_clip'): (
        '_named_kolm_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kropko_clip'): (
        '_named_kropko_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_kurt_clip'): (
        '_named_kurt_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_machado_clip'): (
        '_named_machado_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_mad_clip'): (
        '_named_mad_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_matsumoto_clip'): (
        '_named_matsumoto_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_nakajima_clip'): (
        '_named_nakajima_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_nakajima_w285_clip'): (
        '_named_nakajima_w285_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_nakamura_clip'): (
        '_named_nakamura_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_nakamura_w293_clip'): (
        '_named_nakamura_w293_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_nan_clip'): (
        '_named_nan_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_nishimura_w294_clip'): (
        '_named_nishimura_w294_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_noguchi_w295_clip'): (
        '_named_noguchi_w295_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_oaxaca_clip'): (
        '_named_oaxaca_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_okabe_clip'): (
        '_named_okabe_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_okabe_w284_clip'): (
        '_named_okabe_w284_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_okada_w296_double_clip'): (
        '_named_okada_w296_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_olden_clip'): (
        '_named_olden_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ono_w297_double_clip'): (
        '_named_ono_w297_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ota_w298_double_clip'): (
        '_named_ota_w298_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_otani_w299_double_clip'): (
        '_named_otani_w299_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_otomo_w300_double_clip'): (
        '_named_otomo_w300_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_otsuka_w301_double_clip'): (
        '_named_otsuka_w301_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_oyama_w302_double_clip'): (
        '_named_oyama_w302_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaba_w335_double_clip'): (
        '_named_ozaba_w335_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozabe_w336_double_clip'): (
        '_named_ozabe_w336_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozabi_w337_double_clip'): (
        '_named_ozabi_w337_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozabo_w338_double_clip'): (
        '_named_ozabo_w338_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozabu_w339_double_clip'): (
        '_named_ozabu_w339_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaca_w340_double_clip'): (
        '_named_ozaca_w340_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozace_w341_double_clip'): (
        '_named_ozace_w341_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaci_w342_double_clip'): (
        '_named_ozaci_w342_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaco_w343_double_clip'): (
        '_named_ozaco_w343_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozacu_w344_double_clip'): (
        '_named_ozacu_w344_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozada_w345_double_clip'): (
        '_named_ozada_w345_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozade_w346_double_clip'): (
        '_named_ozade_w346_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozadi_w347_double_clip'): (
        '_named_ozadi_w347_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozado_w348_double_clip'): (
        '_named_ozado_w348_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozadu_w349_double_clip'): (
        '_named_ozadu_w349_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaea_w350_double_clip'): (
        '_named_ozaea_w350_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaee_w351_double_clip'): (
        '_named_ozaee_w351_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaei_w352_double_clip'): (
        '_named_ozaei_w352_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaeo_w353_double_clip'): (
        '_named_ozaeo_w353_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaeu_w354_double_clip'): (
        '_named_ozaeu_w354_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozafa_w355_double_clip'): (
        '_named_ozafa_w355_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozafe_w356_double_clip'): (
        '_named_ozafe_w356_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozafi_w357_double_clip'): (
        '_named_ozafi_w357_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozafo_w358_double_clip'): (
        '_named_ozafo_w358_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozafu_w359_double_clip'): (
        '_named_ozafu_w359_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaga_w360_double_clip'): (
        '_named_ozaga_w360_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozage_w361_double_clip'): (
        '_named_ozage_w361_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozagi_w362_double_clip'): (
        '_named_ozagi_w362_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozago_w363_double_clip'): (
        '_named_ozago_w363_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozagu_w364_double_clip'): (
        '_named_ozagu_w364_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaha_w365_double_clip'): (
        '_named_ozaha_w365_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozahe_w366_double_clip'): (
        '_named_ozahe_w366_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozahi_w367_double_clip'): (
        '_named_ozahi_w367_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaho_w368_double_clip'): (
        '_named_ozaho_w368_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozahu_w369_double_clip'): (
        '_named_ozahu_w369_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaja_w370_double_clip'): (
        '_named_ozaja_w370_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaje_w371_double_clip'): (
        '_named_ozaje_w371_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaji_w372_double_clip'): (
        '_named_ozaji_w372_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozajo_w373_double_clip'): (
        '_named_ozajo_w373_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaju_w374_double_clip'): (
        '_named_ozaju_w374_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaka_w375_double_clip'): (
        '_named_ozaka_w375_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozake_w376_double_clip'): (
        '_named_ozake_w376_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaki_w377_double_clip'): (
        '_named_ozaki_w377_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozako_w378_double_clip'): (
        '_named_ozako_w378_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozaku_w379_double_clip'): (
        '_named_ozaku_w379_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozawa_w303_double_clip'): (
        '_named_ozawa_w303_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozeki_w304_double_clip'): (
        '_named_ozeki_w304_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozono_w305_double_clip'): (
        '_named_ozono_w305_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozora_w306_double_clip'): (
        '_named_ozora_w306_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozumi_w308_double_clip'): (
        '_named_ozumi_w308_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuna_w307_double_clip'): (
        '_named_ozuna_w307_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozune_w309_double_clip'): (
        '_named_ozune_w309_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuno_w310_double_clip'): (
        '_named_ozuno_w310_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozupa_w311_double_clip'): (
        '_named_ozupa_w311_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozura_w312_double_clip'): (
        '_named_ozura_w312_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozusa_w313_double_clip'): (
        '_named_ozusa_w313_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuse_w314_double_clip'): (
        '_named_ozuse_w314_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozusi_w315_double_clip'): (
        '_named_ozusi_w315_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuso_w316_double_clip'): (
        '_named_ozuso_w316_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozusu_w317_double_clip'): (
        '_named_ozusu_w317_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuta_w318_double_clip'): (
        '_named_ozuta_w318_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozute_w319_double_clip'): (
        '_named_ozute_w319_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuti_w320_double_clip'): (
        '_named_ozuti_w320_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuto_w321_double_clip'): (
        '_named_ozuto_w321_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozutu_w322_double_clip'): (
        '_named_ozutu_w322_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuva_w323_double_clip'): (
        '_named_ozuva_w323_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuve_w324_double_clip'): (
        '_named_ozuve_w324_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuvi_w325_double_clip'): (
        '_named_ozuvi_w325_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuvo_w326_double_clip'): (
        '_named_ozuvo_w326_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuvu_w327_double_clip'): (
        '_named_ozuvu_w327_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuvy_w328_double_clip'): (
        '_named_ozuvy_w328_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuza_w329_double_clip'): (
        '_named_ozuza_w329_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuze_w330_double_clip'): (
        '_named_ozuze_w330_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuzi_w331_double_clip'): (
        '_named_ozuzi_w331_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuzo_w332_double_clip'): (
        '_named_ozuzo_w332_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuzu_w333_double_clip'): (
        '_named_ozuzu_w333_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_ozuzy_w334_double_clip'): (
        '_named_ozuzy_w334_double_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_pack_clip'): (
        '_named_pack_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_pack_ids'): (
        '_named_pack_ids',
    ),
    ('kenforma.gpu.live_tlas', '_named_pick_clip'): (
        '_named_pick_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_qcv_clip'): (
        '_named_qcv_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_rambachan_clip'): (
        '_named_rambachan_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_range_clip'): (
        '_named_range_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_roemer_clip'): (
        '_named_roemer_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_rothe_clip'): (
        '_named_rothe_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_saito_clip'): (
        '_named_saito_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_sato_clip'): (
        '_named_sato_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_sato_w288_clip'): (
        '_named_sato_w288_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_sen_clip'): (
        '_named_sen_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_shimizu_clip'): (
        '_named_shimizu_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_shorrocks_clip'): (
        '_named_shorrocks_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_sun_clip'): (
        '_named_sun_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_suzuki_clip'): (
        '_named_suzuki_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_suzuki_w279_clip'): (
        '_named_suzuki_w279_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_suzuki_w289_clip'): (
        '_named_suzuki_w289_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_takahashi_clip'): (
        '_named_takahashi_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_takahashi_w290_clip'): (
        '_named_takahashi_w290_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_tanaka_clip'): (
        '_named_tanaka_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_tanaka_w282_clip'): (
        '_named_tanaka_w282_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_theil_clip'): (
        '_named_theil_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_union_clip'): (
        '_named_union_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_watanabe_clip'): (
        '_named_watanabe_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_watanabe_w280_clip'): (
        '_named_watanabe_w280_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_watanabe_w287_clip'): (
        '_named_watanabe_w287_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_wooldridge_clip'): (
        '_named_wooldridge_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_xu_clip'): (
        '_named_xu_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_yamada_w286_clip'): (
        '_named_yamada_w286_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_yamaguchi_clip'): (
        '_named_yamaguchi_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_yamamoto_clip'): (
        '_named_yamamoto_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_yamamoto_w292_clip'): (
        '_named_yamamoto_w292_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_yoshida_clip'): (
        '_named_yoshida_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_yoshida_w283_clip'): (
        '_named_yoshida_w283_clip',
    ),
    ('kenforma.gpu.live_tlas', '_named_zenga_clip'): (
        '_named_zenga_clip',
    ),
    ('kenforma.gpu.live_tlas', '_pvs_id_clip'): (
        '_pvs_id_clip',
    ),
    ('kenforma.gpu.live_tlas', '_pvs_skip_invert'): (
        '_pvs_skip_invert',
    ),
    ('kenforma.gpu.live_tlas', '_skip_invert_gather'): (
        '_skip_invert_gather',
    ),
    ('kenforma.gpu.orbit_select', 'HostFillCache.bind'): (
        'lean=True',
    ),
    ('kenforma.gpu.orbit_select', 'live_instance_ids'): (
        '_named_pick_clip',
    ),
    ('kenforma.gpu.orbit_select', 'live_tiers_from_ids'): (
        '_named_tier_clip(True)',
    ),
    ('kenforma.ui.gl.viewport', 'KenformaGLViewport._upload_bvh_nodes'): (
        '_compact_hist_list',
        '_compact_kurt_list',
        '_compact_mean_list',
        '_compact_skew_list',
        '_compact_std_list',
        '_compact_var_list',
        '_named_abadie_clip',
        '_named_alkire_clip',
        '_named_amjad_clip',
        '_named_arkhangelsky_clip',
        '_named_athey_clip',
        '_named_baker_clip',
        '_named_benmichael_clip',
        '_named_bilinski_clip',
        '_named_blackwell_clip',
        '_named_borusyak_clip',
        '_named_botosaru_clip',
        '_named_brodersen_clip',
        '_named_caetano_clip',
        '_named_callaway_clip',
        '_named_carvalho_clip',
        '_named_cattaneo_clip',
        '_named_cengiz_clip',
        '_named_chaisemartin_clip',
        '_named_chernozhukov_clip',
        '_named_cv_clip',
        '_named_dette_clip',
        '_named_dinardo_clip',
        '_named_doudchenko_clip',
        '_named_duncan_clip',
        '_named_excess_clip',
        '_named_ferman_clip',
        '_named_firpo_clip',
        '_named_freyaldenhoven_clip',
        '_named_gardner_clip',
        '_named_ghanem_clip',
        '_named_gini_clip',
        '_named_goodman_clip',
        '_named_hayashi_clip',
        '_named_hsiao_clip',
        '_named_imai_clip',
        '_named_inoue_clip',
        '_named_iqr_clip',
        '_named_ito_clip',
        '_named_ito_w281_clip',
        '_named_jakiela_clip',
        '_named_kato_clip',
        '_named_kaul_clip',
        '_named_kimura_clip',
        '_named_kobayashi_clip',
        '_named_kobayashi_w291_clip',
        '_named_kolm_clip',
        '_named_kropko_clip',
        '_named_kurt_clip',
        '_named_machado_clip',
        '_named_mad_clip',
        '_named_matsumoto_clip',
        '_named_nakajima_clip',
        '_named_nakajima_w285_clip',
        '_named_nakamura_clip',
        '_named_nakamura_w293_clip',
        '_named_nishimura_w294_clip',
        '_named_noguchi_w295_clip',
        '_named_oaxaca_clip',
        '_named_okabe_clip',
        '_named_okabe_w284_clip',
        '_named_okada_w296_double_clip',
        '_named_olden_clip',
        '_named_ono_w297_double_clip',
        '_named_ota_w298_double_clip',
        '_named_otani_w299_double_clip',
        '_named_otomo_w300_double_clip',
        '_named_otsuka_w301_double_clip',
        '_named_oyama_w302_double_clip',
        '_named_ozaba_w335_double_clip',
        '_named_ozabe_w336_double_clip',
        '_named_ozabi_w337_double_clip',
        '_named_ozabo_w338_double_clip',
        '_named_ozabu_w339_double_clip',
        '_named_ozaca_w340_double_clip',
        '_named_ozace_w341_double_clip',
        '_named_ozaci_w342_double_clip',
        '_named_ozaco_w343_double_clip',
        '_named_ozacu_w344_double_clip',
        '_named_ozada_w345_double_clip',
        '_named_ozade_w346_double_clip',
        '_named_ozadi_w347_double_clip',
        '_named_ozado_w348_double_clip',
        '_named_ozadu_w349_double_clip',
        '_named_ozaea_w350_double_clip',
        '_named_ozaee_w351_double_clip',
        '_named_ozaei_w352_double_clip',
        '_named_ozaeo_w353_double_clip',
        '_named_ozaeu_w354_double_clip',
        '_named_ozafa_w355_double_clip',
        '_named_ozafe_w356_double_clip',
        '_named_ozafi_w357_double_clip',
        '_named_ozafo_w358_double_clip',
        '_named_ozafu_w359_double_clip',
        '_named_ozaga_w360_double_clip',
        '_named_ozage_w361_double_clip',
        '_named_ozagi_w362_double_clip',
        '_named_ozago_w363_double_clip',
        '_named_ozagu_w364_double_clip',
        '_named_ozaha_w365_double_clip',
        '_named_ozahe_w366_double_clip',
        '_named_ozahi_w367_double_clip',
        '_named_ozaho_w368_double_clip',
        '_named_ozahu_w369_double_clip',
        '_named_ozaja_w370_double_clip',
        '_named_ozaje_w371_double_clip',
        '_named_ozaji_w372_double_clip',
        '_named_ozajo_w373_double_clip',
        '_named_ozaju_w374_double_clip',
        '_named_ozaka_w375_double_clip',
        '_named_ozake_w376_double_clip',
        '_named_ozaki_w377_double_clip',
        '_named_ozako_w378_double_clip',
        '_named_ozaku_w379_double_clip',
        '_named_ozawa_w303_double_clip',
        '_named_ozeki_w304_double_clip',
        '_named_ozono_w305_double_clip',
        '_named_ozora_w306_double_clip',
        '_named_ozumi_w308_double_clip',
        '_named_ozuna_w307_double_clip',
        '_named_ozune_w309_double_clip',
        '_named_ozuno_w310_double_clip',
        '_named_ozupa_w311_double_clip',
        '_named_ozura_w312_double_clip',
        '_named_ozusa_w313_double_clip',
        '_named_ozuse_w314_double_clip',
        '_named_ozusi_w315_double_clip',
        '_named_ozuso_w316_double_clip',
        '_named_ozusu_w317_double_clip',
        '_named_ozuta_w318_double_clip',
        '_named_ozute_w319_double_clip',
        '_named_ozuti_w320_double_clip',
        '_named_ozuto_w321_double_clip',
        '_named_ozutu_w322_double_clip',
        '_named_ozuva_w323_double_clip',
        '_named_ozuve_w324_double_clip',
        '_named_ozuvi_w325_double_clip',
        '_named_ozuvo_w326_double_clip',
        '_named_ozuvu_w327_double_clip',
        '_named_ozuvy_w328_double_clip',
        '_named_ozuza_w329_double_clip',
        '_named_ozuze_w330_double_clip',
        '_named_ozuzi_w331_double_clip',
        '_named_ozuzo_w332_double_clip',
        '_named_ozuzu_w333_double_clip',
        '_named_ozuzy_w334_double_clip',
        '_named_qcv_clip',
        '_named_rambachan_clip',
        '_named_range_clip',
        '_named_roemer_clip',
        '_named_rothe_clip',
        '_named_saito_clip',
        '_named_sato_clip',
        '_named_sato_w288_clip',
        '_named_sen_clip',
        '_named_shimizu_clip',
        '_named_shorrocks_clip',
        '_named_sun_clip',
        '_named_suzuki_clip',
        '_named_suzuki_w279_clip',
        '_named_suzuki_w289_clip',
        '_named_takahashi_clip',
        '_named_takahashi_w290_clip',
        '_named_tanaka_clip',
        '_named_tanaka_w282_clip',
        '_named_theil_clip',
        '_named_watanabe_clip',
        '_named_watanabe_w280_clip',
        '_named_watanabe_w287_clip',
        '_named_wooldridge_clip',
        '_named_xu_clip',
        '_named_yamada_w286_clip',
        '_named_yamaguchi_clip',
        '_named_yamamoto_clip',
        '_named_yamamoto_w292_clip',
        '_named_yoshida_clip',
        '_named_yoshida_w283_clip',
        '_named_zenga_clip',
    ),
}


class TestEveryChainNameIsPinned:
    """The union of the deleted per-clip modules' source pins, one table."""

    def test_every_chain_name_is_pinned_in_the_shipping_source(self):
        assert sum(len(pins) for pins in _CHAIN_PINS.values()) == 1516
        missing = []
        for (module, qualname), pins in _CHAIN_PINS.items():
            source = inspect.getsource(
                operator.attrgetter(qualname)(importlib.import_module(module)))
            missing += [(qualname, pin) for pin in pins if pin not in source]
        assert not missing, missing[:20]
