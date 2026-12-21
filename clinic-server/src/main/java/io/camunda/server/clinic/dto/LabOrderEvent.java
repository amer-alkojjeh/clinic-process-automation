package io.camunda.server.clinic.dto;

/** Kafka demonstration request. The treatment type is not a physical SKU. */
public record LabOrderEvent(String orderId, Long treatmentId, String treatmentType) { }
