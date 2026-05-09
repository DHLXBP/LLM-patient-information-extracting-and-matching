# Excel 到 `patient_evidence_view` 的映射规范

这份规范面向你当前的真实世界数据场景，目标不是让 Excel 直接长成最终知识库格式，而是让 Excel 中的结构化列和自由文本都能稳定落到 `patient_evidence_view`。

## 结论先说

如果数据主要在 Excel 里，最稳的方式是：

- Excel 负责承载原始结构化字段和原始文本字段
- 映射层负责把 Excel 转成统一的 `patient_evidence_view`
- `LLM` 只处理自由文本列中的证据抽取
- `Python` 只处理数值阈值、时间窗、组级逻辑和最终纳排判断

## 推荐的两种 Excel 组织方式

### 方式 A：多 Sheet，推荐

适合真实世界数据长期维护。每类信息一张表，后续扩展最稳。

建议工作簿包含这些 Sheet：

- `patients`
- `diagnoses`
- `labs`
- `symptoms_signs`
- `imaging`
- `pathology`
- `screening`
- `notes`

### 方式 B：单 Sheet，兼容

适合你当前已有一个总表的情况。  
这种方式可以先用，但后续如果检验序列和时间窗判断变多，最好再拆成多 Sheet。

## 通用主键规范

所有 Sheet 都建议至少包含：

- `patient_id`
- `visit_id`
- `screening_date`

说明：

- `patient_id`：患者主键，必须稳定
- `visit_id`：一次住院或一次筛选主键；没有的话可先为空
- `screening_date`：本次 trial 判断的基准日期

## 多 Sheet 规范

### 1. `patients` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `screening_date`
- `age`
- `sex`
- `pregnancy_status`
- `lactation_status`

映射：

- `age` -> `demographics.age`
- `sex` -> `demographics.sex`
- `pregnancy_status` -> `demographics.pregnancy_status`
- `lactation_status` -> `demographics.lactation_status`

### 2. `diagnoses` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `diagnosis_date`
- `diagnosis_name`
- `diagnosis_standard_name`
- `assertion`
- `source_text`
- `source_column`

说明：

- `assertion` 建议统一为 `positive / negative / unknown / conflict`
- `diagnosis_standard_name` 用来做术语归一，例如 `DM / DKD / CKD / CRS`

典型映射：

- `diagnosis_standard_name=DM` 且 `assertion=positive` -> `diagnoses.dm_diagnosis`
- `diagnosis_standard_name=DKD` -> `diagnoses.dkd_diagnosis`
- `diagnosis_standard_name=CKD` -> `diagnoses.ckd_diagnosis`
- `diagnosis_standard_name=CRS` -> `diagnoses.crs_diagnosis`
- `diagnosis_standard_name=精神疾病` -> `diagnoses.psychiatric_disorder`
- `diagnosis_standard_name=智力障碍` -> `diagnoses.cognitive_impairment`

### 3. `labs` Sheet

这一张最关键，必须用长表格式，不要继续堆宽表列。

建议字段：

- `patient_id`
- `visit_id`
- `test_date`
- `test_name`
- `test_standard_name`
- `test_value`
- `unit`
- `abnormal_flag`
- `source_text`

推荐 `test_standard_name`：

- `UACR`
- `UAER`
- `eGFR`
- `Scr`
- `BNP`
- `NT-proBNP`
- `UrineOutput`
- `UrineCreatinineExcretion`
- `Phosphorus`
- `Calcium`
- `iPTH`
- `Hemoglobin`

映射：

- `UACR` -> `renal_labs_and_tests.uacr_measurements`
- `UAER` -> `renal_labs_and_tests.uaer_measurements`
- `eGFR` -> `renal_labs_and_tests.egfr_measurements`
- `Scr` -> `renal_labs_and_tests.scr_measurements`
- `BNP` -> `cardiac_labs_and_tests.bnp_measurements`
- `NT-proBNP` -> `cardiac_labs_and_tests.ntprobnp_measurements`
- `UrineOutput` -> `renal_labs_and_tests.urine_output_measurements`
- `UrineCreatinineExcretion` -> `renal_labs_and_tests.urine_creatinine_excretion_measurements`

补充说明：

- `ckd_stage` 不建议直接人工填；优先由 `eGFR` 派生
- `hyperphosphatemia`、`hypocalcemia_with_ipth_elevated`、`moderate_severe_anemia_without_bleeding` 优先由实验室值和规则派生

### 4. `symptoms_signs` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `event_date`
- `item_name`
- `item_standard_name`
- `assertion`
- `source_text`
- `source_domain`

推荐 `item_standard_name`：

- `edema_head_face`
- `edema_limbs`
- `edema_abdomen_back`
- `generalized_edema`
- `yang_aversion_to_cold`
- `yang_clear_long_urine`
- `yang_pale_face`
- `yang_fatigue`
- `yang_shortness_low_voice`
- `yang_weak_pulse`
- `yang_worse_on_activity`
- `acute_hf_onset`
- `acute_hf_typical_symptom`
- `acute_hf_typical_sign`
- `chronic_hf_symptom`
- `chronic_hf_sign`
- `long_term_nocturia`

映射原则：

- 单一布尔事实 -> 直接落到对应 `judgment` 字段
- 同类多值事实 -> 落到 `list_judgment`

### 5. `imaging` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `report_date`
- `study_type`
- `study_standard_name`
- `finding_standard_name`
- `assertion`
- `report_impression`

推荐 `study_standard_name`：

- `ChestXray`
- `KidneyUltrasound`
- `Echocardiography`

推荐 `finding_standard_name`：

- `acute_hf_cxr_finding`
- `imaging_structural_abnormality`
- `bilateral_small_kidneys`
- `echo_structural_or_functional_abnormality`

### 6. `pathology` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `report_date`
- `pathology_type`
- `finding_standard_name`
- `assertion`
- `report_text`

映射：

- `renal_biopsy_dkd_support`
- `histology_abnormality`

### 7. `screening` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `screening_date`
- `good_adherence`
- `can_understand_questionnaire`
- `informed_consent_signed`
- `study_drug_allergy`
- `other_drug_trial_ongoing`
- `other_drug_trial_within_1_month`
- `hemodialysis_status`

说明：

- 这些字段尽量不要靠 LLM 从病历长文本猜，最好直接来自研究筛选表或人工整理表

### 8. `notes` Sheet

建议字段：

- `patient_id`
- `visit_id`
- `note_date`
- `note_type`
- `note_text`

说明：

- 这张表是给 LLM 用的原文来源，不直接决定数值结论
- 适合放 `现病史 / 既往史 / 出院记录 / 病程记录 / 护理记录 / 中医四诊` 等长文本

## 单 Sheet 兼容规范

如果你当前只有一个总表，建议最少包含这些列：

- `patient_id`
- `visit_id`
- `screening_date`
- `age`
- `sex`
- `pregnancy_status`
- `lactation_status`
- `临床诊断`
- `既往史`
- `现病史`
- `查体`
- `检验摘要`
- `影像摘要`
- `病理摘要`
- `过敏史`
- `筛选信息`

如果已有结构化检验列，也建议直接保留，例如：

- `UACR`
- `UACR_date`
- `UAER`
- `UAER_date`
- `eGFR`
- `eGFR_date`
- `Scr`
- `Scr_date`
- `BNP`
- `BNP_date`
- `NT_proBNP`
- `NT_proBNP_date`

但要注意：

- 单 Sheet 只能方便做“最近一次值”判断
- 你这里有 `3-6 个月内 3 次中 2 次达标`、`48h`、`7d` 这类规则，最终还是更适合转成长表

## 从 Excel 到 `patient_evidence_view` 的映射优先级

### 优先级 1：直接结构化列

例如：

- `age`
- `sex`
- `pregnancy_status`
- `eGFR`
- `BNP`
- `NT-proBNP`
- `hemodialysis_status`

这类字段优先直接入 `patient_evidence_view`，不需要 LLM。

### 优先级 2：结构化枚举或人工整理列

例如：

- `CKD分期`
- `CRS分型`
- `知情同意是否签署`
- `是否参加其他药物试验`

这类字段优先做枚举映射，不先走自由文本推理。

### 优先级 3：自由文本抽取

例如：

- 糖尿病与肾脏异常是否存在因果关系
- 是否明确排除其他肾小球疾病
- 是否属于“其他原因引起的水肿”
- 中医证候描述
- 依从性良好

这类字段由 LLM 从 `notes` 或单 Sheet 的文本列里抽取为 `evidence_items`，再回填到 `patient_evidence_view`。

## 字段命名建议

为了后续最省事，Excel 列名建议尽量和 `patient_evidence_view` 靠近：

- `patient_id`
- `visit_id`
- `screening_date`
- `age`
- `sex`
- `uacr`
- `uaer`
- `egfr`
- `scr`
- `bnp`
- `ntprobnp`
- `hemodialysis_status`
- `good_adherence`
- `informed_consent_signed`

如果你保留中文列名，也建议另外给一层标准名映射表，不要把中文列名直接写死在规则层。

## 一条很重要的实践建议

Excel 里最好区分两类列：

- `raw_*`：原始文本或原始录入值
- `std_*`：标准化后的字段

例如：

- `raw_diagnosis_text`
- `std_ckd_stage`
- `raw_ntprobnp_text`
- `std_ntprobnp_value`

这样后面调试时，我们能同时看到原始来源和归一结果，排错会轻松很多。

## 最小可用映射方案

如果你想先快速跑通一版，最小可用输入至少应覆盖：

- `patient_id`
- `screening_date`
- `age`
- `sex`
- `临床诊断`
- `既往史`
- `现病史`
- `查体`
- `UACR / UAER / eGFR / Scr / BNP / NT-proBNP` 及对应日期
- `妊娠状态`
- `哺乳状态`
- `血透状态`
- `过敏史`
- `其他试验参与史`
- `知情同意`

## 这份规范的使用顺序

建议我们后续按这个顺序推进：

1. 先确认你当前 Excel 是单表还是多表
2. 再列出你现有列名
3. 把现有列名映射到 `patient_evidence_view`
4. 最后再决定哪些字段直接规则判，哪些字段需要 LLM 抽取

这样做的好处是，我们不会一上来就把所有事情都交给 LLM，能先把最稳定的结构化判断部分跑起来。
