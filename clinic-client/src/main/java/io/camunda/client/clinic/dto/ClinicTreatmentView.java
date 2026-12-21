package io.camunda.client.clinic.dto;

public class ClinicTreatmentView {

    private Long id;
    private Long userId;
    private String patientName;
    private String patientEmail;
    private String type;
    private String date;
    private String time;
    private String notes;
    private String status;
    private boolean clinicConfirmed;
    private String decisionMode;
    private String proposedDate;
    private String proposedTime;
    private String clinicComments;

    public ClinicTreatmentView() {
    }

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public Long getUserId() { return userId; }
    public void setUserId(Long userId) { this.userId = userId; }
    public String getPatientName() { return patientName; }
    public void setPatientName(String patientName) { this.patientName = patientName; }
    public String getPatientEmail() { return patientEmail; }
    public void setPatientEmail(String patientEmail) { this.patientEmail = patientEmail; }
    public String getType() { return type; }
    public void setType(String type) { this.type = type; }
    public String getDate() { return date; }
    public void setDate(String date) { this.date = date; }
    public String getTime() { return time; }
    public void setTime(String time) { this.time = time; }
    public String getNotes() { return notes; }
    public void setNotes(String notes) { this.notes = notes; }
    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }
    public boolean isClinicConfirmed() { return clinicConfirmed; }
    public void setClinicConfirmed(boolean clinicConfirmed) { this.clinicConfirmed = clinicConfirmed; }
    public String getDecisionMode() { return decisionMode; }
    public void setDecisionMode(String decisionMode) { this.decisionMode = decisionMode; }
    public String getProposedDate() { return proposedDate; }
    public void setProposedDate(String proposedDate) { this.proposedDate = proposedDate; }
    public String getProposedTime() { return proposedTime; }
    public void setProposedTime(String proposedTime) { this.proposedTime = proposedTime; }
    public String getClinicComments() { return clinicComments; }
    public void setClinicComments(String clinicComments) { this.clinicComments = clinicComments; }
}
