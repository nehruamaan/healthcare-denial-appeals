"""Authored clinical documents (text only). Every paragraph carries hidden fact tags
used for gold-evidence scoring; the tags are never shown to either arm."""
from __future__ import annotations
import datetime as dt, hashlib

SURG = ["Dr. A. Rahman", "Dr. M. Okafor", "Dr. L. Chen", "Dr. S. Moretti", "Dr. P. Banerjee", "Dr. J. Alvarez"]


def _v(case_id: str, n: int, salt: str = "") -> int:
    return int(hashlib.sha1((case_id + salt).encode()).hexdigest(), 16) % n


def _ago(R: dt.date, days: int) -> str:
    return (R - dt.timedelta(days=days)).isoformat()


def _wt_kg(bmi: float, height_cm: float) -> float:
    return round(bmi * (height_cm / 100) ** 2, 1)


def _counter():
    c = [0]
    def nxt():
        c[0] += 1
        return c[0]
    return nxt


class Doc:
    def __init__(self, case_id, n, dtype, title, date, author):
        self.id, self.type, self.title, self.date, self.author = f"D{n:02d}", dtype, title, date, author
        self.paras: list[dict] = []
        self.case_id = case_id

    def p(self, text: str, tags: tuple[str, ...] = ()):
        self.paras.append({"id": f"{self.id}.p{len(self.paras)+1}", "text": text, "tags": list(tags)})
        return self

    def to_dict(self):
        return {"id": self.id, "type": self.type, "title": self.title, "date": self.date, "author": self.author,
                "paragraphs": self.paras}


def build_docs(case_id: str, F: dict, P: dict, R: dt.date, height_cm: float, pw: str) -> list[Doc]:
    fam = case_id[:2]
    surg = SURG[_v(case_id, len(SURG))]
    import re as _re
    name = _re.sub(r"\d+", "", f"{P['first']} {P['last']}")
    age, sex = F.get("age", P["age"]), ("man" if P["sex"] == "M" else "woman")
    docs: list[Doc] = []
    if fam == "SL":
        docs += _sleep(case_id, F, pw, R, name, age, sex, surg, height_cm)
    elif fam == "BA":
        docs += _bariatric(case_id, F, R, name, age, sex, surg, height_cm)
    else:
        docs += _lumbar(case_id, F, pw, R, name, age, sex, surg)
    return docs


# ------------------------------------------------------------------ sleep
def _sleep(cid, F, pw, R, name, age, sex, surg, h):
    docs: list[Doc] = []
    n = _counter()
    v = _v(cid, 3)
    if pw in ("cpap_initial", "cpap_continuation"):
        if pw == "cpap_initial":
            d = Doc(cid, n(), "sleep_study", "Sleep study report", _ago(R, 40), "Sleep Disorders Center")
            ahi = F["ahi"]
            if F["sleep_test_type"] == "HST":
                d.p(f"Home sleep apnea test (type III portable monitor), one night, technically adequate recording of {6 + v} hours. Patient: {name}, {age}-year-old {sex}.", ("sleep_test_type",))
                d.p(f"Respiratory event index (AHI) {ahi:.1f} events per hour. Lowest oxygen saturation {88 + v}%. No significant central events.", ("ahi",))
            else:
                d.p(f"Attended in-laboratory polysomnography, total sleep time {380 + 12 * v} minutes. Patient: {name}, {age}-year-old {sex}.", ("sleep_test_type",))
                d.p(f"Apnea-hypopnea index (AHI) {ahi} events per hour overall; {'supine AHI higher' if v == 1 else 'no marked positional dependence'}. Nadir SpO2 {86 + v}%.", ("ahi",))
            d.p("Interpretation: " + ("obstructive sleep apnea, mild range." if ahi < 15 else "obstructive sleep apnea, moderate range."))
            docs.append(d)
            c = Doc(cid, n(), "clinic_note", "Sleep medicine clinic note", _ago(R, 25), surg)
            if F.get("osa_symptoms"):
                c.p(f"Reports excessive daytime sleepiness, Epworth Sleepiness Scale {12 + v}/24, unrefreshing sleep and poor concentration at work.", ("osa_symptoms",))
            else:
                c.p(f"Denies daytime sleepiness (Epworth {3 + v}/24). Bed partner reports snoring. No cognitive complaints, no insomnia.", ("osa_symptoms",))
            if F.get("cardiovascular_disease"):
                c.p("History of hypertension, on lisinopril 20 mg daily with home readings around 148/92 mmHg.", ("cardiovascular_disease",))
            else:
                c.p("No history of hypertension, ischemic heart disease, arrhythmia or stroke. Blood pressure 118/74 mmHg today.", ("cardiovascular_disease",))
            c.p(f"Plan: request authorization for an auto-titrating CPAP (HCPCS E0601) for an initial 90-day trial, referenced to the {'home sleep test' if F['sleep_test_type']=='HST' else 'polysomnography'} dated {_ago(R, 40)}.")
            docs.append(c)
            if cid == "SL-04":
                o = Doc(cid, n(), "outside_record", "Outside primary care note (older)", _ago(R, 700), "Primary care")
                o.p("Snoring noted. Advised on weight and sleep position. No sleep study performed at that time.")
                docs.append(o)
        else:  # continuation
            d = Doc(cid, n(), "pap_download", "CPAP compliance download, 30-day period", _ago(R, 7), "DME supplier")
            d.p(f"Report period: {_ago(R, 37)} to {_ago(R, 7)} (30 consecutive days), device auto-CPAP, serial redacted.", ("pap_window",))
            d.p(f"Percent of nights with device use: {F['pap_pct_nights_used']}%. Average usage {F['pap_avg_hours_per_24h']} hours per night of use.", ("pap_pct_nights_used", "pap_avg_hours_per_24h"))
            d.p(f"Residual AHI on therapy {2.1 + v * 0.4:.1f} events per hour; leak within acceptable range.", ("ahi_improved_during_trial",))
            docs.append(d)
            c = Doc(cid, n(), "clinic_note", "Sleep medicine 90-day follow-up", _ago(R, 5), surg)
            c.p("Initial 90-day CPAP trial completed. Baseline AHI was 18 events per hour; residual AHI on device is now low, an improvement.", ("ahi_improved_during_trial",))
            c.p("Daytime sleepiness and morning headaches have resolved; patient reports feeling rested.", ("symptoms_resolved_during_trial",))
            c.p("Plan: request continuation of CPAP coverage after the 90-day trial.")
            docs.append(c)
    else:  # hgns
        d = Doc(cid, n(), "sleep_study", "Polysomnography report", _ago(R, 120), "Sleep Disorders Center")
        d.p(f"Attended in-laboratory polysomnography. Patient: {name}, {age}-year-old {sex}.", ("sleep_test_type",))
        d.p(f"Apnea-hypopnea index {F['ahi']} events per hour. Lowest SpO2 {80 + v}%.", ("ahi",))
        d.p(f"Event breakdown: central and mixed apneas together account for {F['central_plus_mixed_pct_of_ahi']}% of the total AHI; the remainder are obstructive.", ("central_plus_mixed_pct_of_ahi",))
        docs.append(d)
        e = Doc(cid, n(), "dise_report", "Drug-induced sleep endoscopy report", _ago(R, 60), surg)
        e.p("Drug-induced sleep endoscopy under propofol sedation with dynamic evaluation of velum, oropharynx, tongue base and epiglottis.")
        e.p("Velum: anterior-posterior collapse only; no complete concentric collapse at the soft palate level. Tongue base: partial collapse.", ("complete_concentric_collapse_soft_palate",))
        docs.append(e)
        pap = Doc(cid, n(), "pap_history", "Positive airway pressure history", _ago(R, 45), "Sleep medicine")
        if F.get("pap_treatment_failure"):
            pap.p("Adherent to auto-CPAP for 4 months with download-confirmed use above 6 hours per night. Titration with pressures up to 14 cm H2O and mask refits.")
            pap.p("Residual AHI on therapy remained 21 events per hour, so PAP has not eliminated the sleep apnea.", ("pap_treatment_failure",))
        else:
            pap.p("Auto-CPAP trial of 3 months with two mask refits and humidification changes.")
            pap.p("Device downloads show use of 4 hours or less per night on most nights; the patient cannot tolerate pressure and cannot use PAP more than 4 hours a night on 5 nights a week.", ("pap_intolerance",))
        docs.append(pap)
        s = Doc(cid, n(), "clinic_note", "Surgical consultation, upper airway stimulation", _ago(R, 30), surg)
        s.p(f"Height {h:.0f} cm, weight {_wt_kg(F['bmi'], h)} kg, body mass index {F['bmi']} kg/m2.", ("bmi",))
        s.p("Request: implantation of a hypoglossal nerve stimulator (Inspire upper airway stimulation system) for moderate to severe obstructive sleep apnea.")
        docs.append(s)
    return docs


# ------------------------------------------------------------------ bariatric
def _bariatric(cid, F, R, name, age, sex, surg, h):
    docs: list[Doc] = []
    n = _counter()
    v = _v(cid, 3)
    bmi, wt = F["bmi"], _wt_kg(F["bmi"], h)
    com = set(F.get("comorbidities", []))
    c = Doc(cid, n(), "surgeon_consult", "Bariatric surgery consultation", _ago(R, 7), surg)
    c.p(f"{name}, {age}-year-old {sex}, referred for bariatric surgery (sleeve gastrectomy or Roux-en-Y gastric bypass).", ("age",))
    c.p(f"Measured at the start of the preoperative program: height {h:.0f} cm, weight {wt} kg, BMI {bmi} kg/m2.", ("bmi",))
    c.p("Comorbidities: " + (", ".join(sorted(x.replace('_', ' ') for x in com)) if com else "none documented; no cardiac history; no prior bariatric surgery") + ".", ("comorbidities",))
    if "hypertension" in com:
        c.p("Hypertension is controlled on a single agent (amlodipine 5 mg daily); office pressure 126/78 mmHg. Not refractory to treatment.", ("hypertension_agents",))
    if "hyperlipidemia" in com:
        c.p("Hyperlipidemia treated with atorvastatin 20 mg; LDL 96 mg/dL on the most recent panel.", ("hyperlipidemia",))
    if "type2_diabetes" in com:
        c.p(f"Type 2 diabetes on metformin 2000 mg daily plus a GLP-1 receptor agonist and a structured diet plan; HbA1c {F['hba1c']}% on {_ago(R, 30)}, despite optimized lifestyle and medical management.", ("type2_diabetes", "diabetes_optimized_care", "hba1c"))
    if F.get("tobacco_status") == "current":
        c.p("Tobacco: smokes about one pack per day, no quit date set, no cessation program started.", ("tobacco_status",))
    else:
        c.p("Tobacco: never smoker. No history of substance use disorder.", ("tobacco_status", "substance_history"))
    c.p("Medical causes of obesity were considered (thyroid and cortisol screening unremarkable) and a complete medical history was obtained. The surgeon discussed risks and benefits, lifelong follow-up, self-care requirements and expected skin changes; the patient demonstrated understanding.", ("medical_causes_of_obesity_considered", "surgeon_risk_benefit_discussion_documented"))
    c.p("The surgeon and facility are credentialed for bariatric surgery by the plan.", ("credentialed_surgeon_and_facility",))
    if cid == "BA-10":
        c.p("Behavioral health evaluation: not obtained. No psychological or behavioral evaluation is on file.", ("psychological_clearance",))
    if cid in ("BA-04", "BA-07", "BA-09"):   # v2
        c.p("FDA-approved weight-loss pharmacotherapy was considered and discussed during the supervised program; it was judged unlikely to achieve sufficient durable weight loss on its own.", ("pharmacotherapy_considered",))
    docs.append(c)
    months = F["supervised_program_months_without_gaps"]
    sessions = F["behavioral_program_sessions"]
    end_days = 14 if sessions == 26 else (30 if cid == "BA-07" else 14)
    start = _ago(R, end_days + int(months * 30.4))
    p = Doc(cid, n(), "weight_program", "Medically supervised weight management program summary", _ago(R, end_days), "Weight management clinic")
    if cid == "BA-07":
        p.p(f"Physician-supervised program, {sessions} sessions over {months} months, from {start} to {_ago(R, end_days)}. This was a stand-alone clinic program, not part of a multidisciplinary bariatric surgery program.", ("supervised_program_months_without_gaps", "behavioral_program_sessions", "multidisciplinary_bariatric_program_months"))
    else:
        p.p(f"Physician- and dietitian-supervised weight management, {sessions} weekly sessions over {months} months, from {start} to {_ago(R, end_days)} (ended {end_days // 7} weeks before this request).", ("supervised_program_months_without_gaps", "behavioral_program_sessions", "behavioral_program_final_session_years_before_surgery"))
    p.p("Each month's record documents vital signs including weight, the current dietary plan, the physical activity program and behavioral interventions. Weight loss was not sustained and the patient regained to baseline.", ("monthly_program_documentation", "program_has_nutrition_activity_behavior", "failed_medical_weight_management", "prior_weight_loss_attempt_unsuccessful", "program_participation_documented", "supervised_conservative_care_refractory_months"))
    docs.append(p)
    nu = Doc(cid, n(), "nutrition_eval", "Registered dietitian nutritional evaluation", _ago(R, 50), "Clinical nutrition")
    nu.p("Comprehensive nutritional assessment completed, including diet history, micronutrient screening and counseling on pre- and post-operative eating.", ("nutritional_evaluation",))
    docs.append(nu)
    if cid != "BA-10":
        mo = F["behavioral_health_evaluation_months_before_request"]
        days = int(mo * 30.4)
        ps = Doc(cid, n(), "psych_eval", "Psychological evaluation for bariatric surgery", _ago(R, days), "Clinical psychologist")
        ps.p(f"Psychological evaluation dated {_ago(R, days)}. Assessed psychosocial functioning, substance use, and eating behaviors; no maladaptive eating disorder identified.", ("behavioral_health_assessment",))
        ps.p("No behavioral health contraindication to the proposed surgery. The patient is cleared for bariatric surgery without reservation, understands the risks and benefits, and is willing and able to comply with pre- and post-operative plans.", ("psychological_clearance", "mental_health_clearance", "behavioral_health_evaluation_months_before_request"))
        docs.append(ps)
    if "osa" in com:
        sl = Doc(cid, n(), "sleep_study", "Polysomnography report", _ago(R, 200), "Sleep Disorders Center")
        sl.p(f"Attended polysomnography: apnea-hypopnea index {F['ahi']} events per hour, severe obstructive sleep apnea. Patient is on CPAP.", ("ahi", "osa"))
        docs.append(sl)
    return docs


# ------------------------------------------------------------------ lumbar
def _lumbar(cid, F, pw, R, name, age, sex, surg):
    docs: list[Doc] = []
    n = _counter()
    v = _v(cid, 3)
    c = Doc(cid, n(), "surgeon_consult", "Spine surgery consultation", _ago(R, 20), surg)
    c.p(f"{name}, {age}-year-old {sex}, single-level surgical evaluation. Neurologic examination performed and documented by the surgeon today: no focal weakness, no cauda equina signs.", ("neurologic_exam_documented_by_surgeon",))
    com = set(F.get("comorbidities", []))
    if F.get("tobacco_status") == "current":
        c.p("Tobacco: smokes one pack per day, no cessation attempt, and no nicotine or cotinine test has been obtained.", ("tobacco_status",))
    else:
        c.p("Tobacco: never smoker.", ("tobacco_status",))
    if "type2_diabetes" in com:
        c.p(f"Type 2 diabetes. HbA1c {F['hba1c']}% drawn {_ago(R, 14)}, two weeks before this visit. No weakness or cauda equina signs, so no urgent surgical indication.", ("type2_diabetes", "hba1c"))
    else:
        c.p("Not diabetic.", ("type2_diabetes",))
    if pw == "lumbar_fusion_repeat":
        mo = F["months_since_initial_fusion"]
        c.p(f"Previous instrumented lumbar fusion performed {mo} months ago. Initially had significant relief of pain after the first surgery, and now has persistent axial low back pain refractory to medication and physical therapy.", ("months_since_initial_fusion", "significant_relief_after_first_surgery", "refractory_to_medical_management_with_persistent_axial_pain"))
        c.p("Rationale for repeat surgery over less invasive treatment: injections and bracing have been tried without durable benefit and imaging shows remediable pathology.", ("rationale_surgery_over_less_invasive_documented",))
        c.p("The patient signed documentation that they took part in the decision and understand the high rate of failure and complications of repeat fusion.", ("signed_informed_decision_documented",))
        im = Doc(cid, n(), "imaging", "CT lumbar spine with reconstructions", _ago(R, 35), "Radiology")
        im.p(f"Lack of bridging bone across the L4-L5 interbody space and lucency around the screws, consistent with pseudarthrosis, {F['months_since_initial_fusion']} months after fusion. No screw fracture, loosening or rod breakage; hardware intact.", ("pseudarthrosis_on_imaging", "hardware_failure_on_imaging"))
        docs += [c, im]
    elif F.get("cobb_angle"):
        c.p(f"Progressive adult idiopathic scoliosis with functional impairment (cannot stand more than 20 minutes or walk a block). {F['conservative_care_months']} months of conservative care with in-person physical therapy and NSAIDs within the past year, without relief.", ("functional_impairment", "conservative_care_months"))
        im = Doc(cid, n(), "imaging", "Standing full-length spine radiographs", _ago(R, 40), "Radiology")
        im.p(f"Lumbar curve Cobb angle measured at {F['cobb_angle']} degrees; skeletally mature. No spinal cord compression.", ("cobb_angle",))
        if cid in ("LF-01", "LF-02"):   # v2
            im.p("No spondylolisthesis. Flexion-extension views show no abnormal translation or angular instability.", ("meyerding_grade", "translation_mm"))
        docs += [c, im]
    elif cid == "LF-10":
        c.p("Three years of chronic low back pain without leg symptoms. Has completed 12 months of conservative care including in-person physical therapy and NSAIDs within the past year.", ("conservative_care_months", "cnlbp_only"))
        im = Doc(cid, n(), "imaging", "MRI lumbar spine", _ago(R, 45), "Radiology")
        im.p("L4-L5 disc desiccation and height loss consistent with degenerative disc disease. No spinal stenosis. No spondylolisthesis.", ("ddd_only", "stenosis_on_imaging"))
        docs += [c, im]
    else:
        iso = cid in ("LF-06", "LF-07")
        mon = F["conservative_care_months"]
        if iso:
            c.p(f"Persistent mechanical low back pain with functional loss (unable to do household chores or work shifts). {mon} months of conservative care: in-person physical therapy plus NSAIDs, within the past year, without lasting relief.", ("persistent_back_pain_with_functional_loss", "conservative_care_months", "symptomatic_unremitting_pain_radiculopathy_or_claudication"))
            if cid == "LF-06":
                c.p("No severe or progressive neurologic symptoms; strength full.", ("severe_or_rapidly_progressive_neuro_symptoms",))
            im = Doc(cid, n(), "imaging", "Lumbar radiographs with flexion-extension views", _ago(R, 38), "Radiology")
            gr = {1: "I", 2: "II"}[F["meyerding_grade"]]
            im.p(f"Pars interarticularis defect at L5 (isthmic spondylolisthesis) seen on the lateral radiograph. Meyerding grade {gr} anterolisthesis of L5 on S1; {F['translation_mm']} mm of translation between flexion and extension.", ("pars_defect_on_xray", "meyerding_grade", "translation_mm"))
            if cid == "LF-06":   # v2
                im.p("No scoliosis on standing views.", ("cobb_angle",))
        else:  # degenerative spondylolisthesis with stenosis (LF-08/09)
            c.p(f"Neurogenic claudication with leg pain on walking and significant functional impairment. {mon} months of conservative care: in-person physical therapy plus NSAIDs, within the past year. No weakness or cauda equina signs.", ("neurogenic_claudication_or_radicular_pain_with_functional_impairment", "symptomatic_unremitting_pain_radiculopathy_or_claudication", "conservative_care_months"))
            im = Doc(cid, n(), "imaging", "MRI lumbar spine and flexion-extension radiographs", _ago(R, 38), "Radiology")
            im.p(f"Degenerative spondylolisthesis, Meyerding grade II, L4 on L5, with {F['translation_mm']} mm of translation on flexion-extension films. Moderate to severe central canal stenosis at L4-L5 on MRI.", ("meyerding_grade", "translation_mm", "stenosis_on_imaging"))
        pt = Doc(cid, n(), "pt_summary", "Physical therapy discharge summary", _ago(R, 25), "Physical therapist")
        pt.p(f"In-person physical therapy over {F['conservative_care_months']} months, attended all scheduled visits. Discharged without sustained improvement; recommends surgical opinion.", ("conservative_care_months", "conservative_care_weeks"))
        docs += [c, im, pt]
    return docs
