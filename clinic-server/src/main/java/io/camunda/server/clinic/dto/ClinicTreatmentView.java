package io.camunda.server.clinic.dto;

public class ClinicTreatmentView {

    private final Long id;
    private final Long userId;
    private final String patientName;
    private final String patientEmail;
    private final String type;
    private final String date;
    private final String time;
    private final String notes;
    private final String status;
    private final boolean clinicConfirmed;
    private final String decisionMode;
    private final String proposedDate;
    private final String proposedTime;
    private final String clinicComments;

    public ClinicTreatmentView(Long id, Long userId, String patientName, String patientEmail,
                               String type, String date, String time, String notes, String status, boolean clinicConfirmed,
                               String decisionMode, String proposedDate, String proposedTime, String clinicComments) {
        this.id = id;
        this.userId = userId;
        this.patientName = patientName;
        this.patientEmail = patientEmail;
        this.type = type;
        this.date = date;
        this.time = time;
        this.notes = notes;
        this.status = status;
        this.clinicConfirmed = clinicConfirmed;
        this.decisionMode = decisionMode;
        this.proposedDate = proposedDate;
        this.proposedTime = proposedTime;
        this.clinicComments = clinicComments;
    }

    public Long getId() { return id; }
    public Long getUserId() { return userId; }
    public String getPatientName() { return patientName; }
    public String getPatientEmail() { return patientEmail; }
    public String getType() { return type; }
    public String getDate() { return date; }
    public String getTime() { return time; }
    public String getNotes() { return notes; }
    public String getStatus() { return status; }
    public boolean isClinicConfirmed() { return clinicConfirmed; }
    public String getDecisionMode() { return decisionMode; }
    public String getProposedDate() { return proposedDate; }
    public String getProposedTime() { return proposedTime; }
    public String getClinicComments() { return clinicComments; }
}
