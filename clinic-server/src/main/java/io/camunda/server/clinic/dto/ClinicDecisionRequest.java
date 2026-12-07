package io.camunda.server.clinic.dto;

public record ClinicDecisionRequest(String proposedDate, String proposedTime, String comments) {
}
