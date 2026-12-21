package io.camunda.client.clinic.dto;

import java.io.Serializable;
import java.sql.Time;
import java.util.Date;

public class Treatment implements Serializable {
    private Long id;
    private Long userId;
    private String processInstanceId;
    private String patientProcessInstanceId;
    private AppointmentStatus status;
    private String type;
    private Date date;
    private Time time;
    private Date proposedDate;
    private Time proposedTime;
    private String clinicComments;
    private boolean clinicConfirmed;
    private boolean next;
    private String notes;

    public enum AppointmentStatus {
        ACTIVE, COMPLETED, CANCELED, AWAITING_CLINIC_DECISION, AWAITING_PATIENT_RESPONSE, CONFIRMED
    }

    public Treatment(Long userId, String type, Date date, Time time, String notes, AppointmentStatus status) {
        this.userId = userId;
        this.status = status;
        this.type = type;
        this.date = date;
        this.time = time;
        this.notes = notes;
    }

    public Treatment() {
    }

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public Long getUserId() { return userId; }
    public void setUserId(Long userId) { this.userId = userId; }
    public String getProcessInstanceId() { return processInstanceId; }
    public void setProcessInstanceId(String processInstanceId) { this.processInstanceId = processInstanceId; }
    public String getPatientProcessInstanceId() { return patientProcessInstanceId; }
    public void setPatientProcessInstanceId(String patientProcessInstanceId) { this.patientProcessInstanceId = patientProcessInstanceId; }
    public AppointmentStatus getStatus() { return status; }
    public void setStatus(AppointmentStatus status) { this.status = status; }
    public String getType() { return type; }
    public void setType(String type) { this.type = type; }
    public Date getDate() { return date; }
    public void setDate(Date date) { this.date = date; }
    public Time getTime() { return time; }
    public void setTime(Time time) { this.time = time; }
    public Date getProposedDate() { return proposedDate; }
    public void setProposedDate(Date proposedDate) { this.proposedDate = proposedDate; }
    public Time getProposedTime() { return proposedTime; }
    public void setProposedTime(Time proposedTime) { this.proposedTime = proposedTime; }
    public String getClinicComments() { return clinicComments; }
    public void setClinicComments(String clinicComments) { this.clinicComments = clinicComments; }
    public boolean isClinicConfirmed() { return clinicConfirmed; }
    public void setClinicConfirmed(boolean clinicConfirmed) { this.clinicConfirmed = clinicConfirmed; }
    public boolean isNext() { return next; }
    public void setNext(boolean next) { this.next = next; }
    public String getNotes() { return notes; }
    public void setNotes(String notes) { this.notes = notes; }
}
