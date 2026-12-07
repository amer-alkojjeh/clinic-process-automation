package io.camunda.server.clinic.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

public record FeedbackRequest(
        @NotNull @Positive Long userId,
        @NotBlank @Pattern(regexp = "^(Excellent|Good|Satisfactory|Poor)$") String rating,
        @Size(max = 2000) String comments) {
}
