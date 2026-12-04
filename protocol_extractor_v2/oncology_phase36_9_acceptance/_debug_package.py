import csr_package_readiness as readiness
import study_package_gate as gate
import tests_regression as regression

synthetic = "SYN-P369-8801"
proto = (
    f"SYNTHETIC FIXTURE — not a clinical study\nProtocol Number: {synthetic}\n"
    "Sponsor: Synthetic Sponsor\nInvestigational Product: Synthetic Device\n"
    "Indication: Synthetic Condition\nA study of the synthetic device."
)
sap = f"Statistical Analysis Plan\nProtocol Number: {synthetic}\nAnalysis of the synthetic endpoint."
tlf = f"Table 14.1 Synthetic counts\nStudy {synthetic}\nArm A 1/10 (10.0%). SYNTHETIC FIXTURE."
valid = gate.assess_package([
    regression._doc("protocol", "synthetic_protocol.pdf", proto),
    regression._doc("sap", "synthetic_sap.pdf", sap),
    regression._doc("tlf", "synthetic_tlf.pdf", tlf),
], required_types=("sap", "tlf"))
print(valid.summary())
print(readiness.dependency_report(valid))
