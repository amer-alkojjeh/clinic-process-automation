package io.camunda.client.clinic.controller;

import io.camunda.client.clinic.config.ClinicStaffPrincipal;
import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.ClinicTreatmentView;
import io.camunda.client.clinic.dto.ClinicInvoiceView;
import io.camunda.client.clinic.dto.ClinicStaffCreateRequest;
import io.camunda.client.clinic.dto.Treatment;
import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import jakarta.servlet.http.HttpSession;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.core.session.SessionInformation;
import org.springframework.security.core.session.SessionRegistry;
import org.springframework.security.core.session.SessionRegistryImpl;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.servlet.mvc.support.RedirectAttributes;
import reactor.core.publisher.Mono;

import java.sql.Date;
import java.sql.Time;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.List;

@Controller
public class UserController {

    private static final Logger LOG = LoggerFactory.getLogger(UserController.class);
    private final UserService userService;
    private SessionRegistry sessionRegistry = new SessionRegistryImpl();

    public UserController(UserService userService) {
        this.userService = userService;
    }

    @Autowired
    public void setSessionRegistry(SessionRegistry sessionRegistry) {
        this.sessionRegistry = sessionRegistry;
    }

    @GetMapping("/register")
    public String showRegisterPage() { return "register"; }

    @GetMapping("/login")
    public String login() { return "index"; }

    @GetMapping("/")
    public String index() { return "index"; }

    @GetMapping("/dashboard")
    public Mono<String> dashboard(HttpSession session, Model model) {
        User user = (User) session.getAttribute("user");
        if (user == null) {
            model.addAttribute("error", "User not found. Please log in.");
            return Mono.just("redirect:/login");
        }
        model.addAttribute("userId", user.getId());

        return userService.getTreatmentsForUser(user.getId())
                .map(response -> {
                    model.addAttribute("treatments", response.getBody());
                    return "dashboard";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not load patient treatment history: {}", error.getMessage());
                    model.addAttribute("historyError", "Treatment history could not be loaded. Please try again.");
                    return Mono.just("dashboard");
                });
    }

    @GetMapping("/notifications")
    public Mono<String> patientNotifications(HttpSession session, Model model) {
        User user = (User) session.getAttribute("user");
        if (user == null) return Mono.just("redirect:/login");
        return userService.getPatientNotifications(user.getId())
                .map(response -> {
                    model.addAttribute("notifications", response.getBody() == null
                            ? List.of() : response.getBody());
                    return "notifications";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not load patient notifications: {}", error.getMessage());
                    model.addAttribute("notifications", List.of());
                    model.addAttribute("error", "Notifications are currently unavailable.");
                    return Mono.just("notifications");
                });
    }

    @PostMapping("/notifications/{id}/read")
    public Mono<String> markPatientNotificationRead(
            @org.springframework.web.bind.annotation.PathVariable Long id,
            HttpSession session, RedirectAttributes redirectAttributes) {
        User user = (User) session.getAttribute("user");
        if (user == null) return Mono.just("redirect:/login");
        return userService.markPatientNotificationRead(id, user.getId())
                .thenReturn("redirect:/notifications")
                .onErrorResume(error -> {
                    LOG.warn("Could not mark notification as read: {}", error.getMessage());
                    redirectAttributes.addFlashAttribute("error", "Notification could not be updated.");
                    return Mono.just("redirect:/notifications");
                });
    }

    @GetMapping("/treatments/{treatmentId}")
    public Mono<String> openTreatment(
            @org.springframework.web.bind.annotation.PathVariable Long treatmentId,
            HttpSession session,
            RedirectAttributes redirectAttributes) {
        User user = (User) session.getAttribute("user");
        if (user == null) {
            return Mono.just("redirect:/login");
        }

        return userService.getTreatment(treatmentId, user.getId())
                .map(response -> {
                    Treatment treatment = response.getBody();
                    if (treatment == null) {
                        redirectAttributes.addFlashAttribute("historyError", "Treatment not found.");
                        return "redirect:/dashboard";
                    }
                    session.setAttribute("treatment", treatment);
                    return "redirect:/treatmentStatus";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not reopen patient treatment {}: {}", treatmentId, error.getMessage());
                    redirectAttributes.addFlashAttribute("historyError", "Treatment could not be opened.");
                    return Mono.just("redirect:/dashboard");
                });
    }

    @GetMapping("/treatments/{treatmentId}/invoice")
    public Mono<String> checkoutDraft(
            @org.springframework.web.bind.annotation.PathVariable Long treatmentId,
            HttpSession session, Model model, RedirectAttributes redirectAttributes) {
        User user = (User) session.getAttribute("user");
        if (user == null) return Mono.just("redirect:/login");

        return userService.getCheckoutDraft(treatmentId, user.getId())
                .map(response -> {
                    ClinicInvoiceView draft = response.getBody();
                    if (draft == null) {
                        redirectAttributes.addFlashAttribute("historyError",
                                "The checkout draft is not available yet.");
                        return "redirect:/dashboard";
                    }
                    model.addAttribute("invoice", draft);
                    return "checkout-draft";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not load checkout draft for treatment {}: {}",
                            treatmentId, error.getMessage());
                    redirectAttributes.addFlashAttribute("historyError",
                            "The checkout draft is not available yet.");
                    return Mono.just("redirect:/dashboard");
                });
    }

    @GetMapping("/treatmentSent")
    public Mono<String> treatmentSentPage(HttpSession session, Model model) {
        Treatment treatment = (Treatment) session.getAttribute("treatment");
        User user = (User) session.getAttribute("user");
        if (treatment == null || user == null) {
            model.addAttribute("error", "No treatment or user information found.");
            return Mono.just("redirect:/dashboard");
        }
        addTreatmentDetails(model, user, treatment);
        model.addAttribute("statusMessage", statusMessage(treatment));
        return Mono.just("treatmentSent");
    }

    @GetMapping("/treatmentStatus")
    public Mono<String> treatmentStatus(HttpSession session, Model model) {
        Treatment current = (Treatment) session.getAttribute("treatment");
        User user = (User) session.getAttribute("user");
        if (current == null || current.getId() == null || user == null) {
            model.addAttribute("error", "No active treatment request was found.");
            return Mono.just("redirect:/dashboard");
        }

        return userService.getTreatment(current.getId(), user.getId())
                .map(response -> {
                    Treatment updated = response.getBody();
                    if (updated == null) {
                        model.addAttribute("statusMessage", "The treatment status is currently unavailable.");
                        return "treatmentSent";
                    }
                    session.setAttribute("treatment", updated);
                    addTreatmentDetails(model, user, updated);

                    if (updated.getStatus() == Treatment.AppointmentStatus.AWAITING_PATIENT_RESPONSE) {
                        if (updated.isClinicConfirmed()) {
                            model.addAttribute("date", updated.getDate());
                            model.addAttribute("time", updated.getTime());
                            return "confirmation";
                        }
                        model.addAttribute("date", updated.getProposedDate());
                        model.addAttribute("time", updated.getProposedTime());
                        model.addAttribute("comment", updated.getClinicComments());
                        return "alteration";
                    }

                    model.addAttribute("statusMessage", statusMessage(updated));
                    return "treatmentSent";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not refresh treatment status: {}", error.getMessage());
                    model.addAttribute("statusMessage", "The latest status could not be loaded. Please try again.");
                    return Mono.just("treatmentSent");
                });
    }

    @GetMapping("/feedback")
    public Mono<String> feedbackPage(HttpSession session, Model model) {
        User user = (User) session.getAttribute("user");
        Treatment treatment = (Treatment) session.getAttribute("treatment");
        if (user == null || treatment == null || treatment.getId() == null) {
            model.addAttribute("error", "No treatment is available for feedback.");
            return Mono.just("redirect:/dashboard");
        }

        return userService.isFeedbackAvailable(treatment.getId(), user.getId())
                .map(response -> {
                    addTreatmentDetails(model, user, treatment);
                    if (Boolean.TRUE.equals(response.getBody())) {
                        return "feedback";
                    }
                    model.addAttribute("statusMessage", "Feedback becomes available after your appointment.");
                    return "treatmentSent";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not check feedback availability: {}", error.getMessage());
                    model.addAttribute("statusMessage", "Feedback availability could not be checked. Please try again.");
                    return Mono.just("treatmentSent");
                });
    }

    @PostMapping("/submitFeedback")
    public Mono<String> submitFeedback(
            @RequestParam String rating,
            @RequestParam(required = false) String comments,
            HttpSession session,
            Model model,
            RedirectAttributes redirectAttributes) {
        User user = (User) session.getAttribute("user");
        Treatment treatment = (Treatment) session.getAttribute("treatment");
        if (user == null || treatment == null || treatment.getId() == null) {
            model.addAttribute("error", "No treatment is available for feedback.");
            return Mono.just("redirect:/dashboard");
        }

        return userService.submitFeedback(treatment.getId(), user.getId(), rating, comments)
                .map(response -> {
                    treatment.setStatus(Treatment.AppointmentStatus.COMPLETED);
                    session.setAttribute("treatment", treatment);
                    return "redirect:/feedbackSubmitted";
                })
                .onErrorResume(error -> {
                    LOG.warn("Feedback submission failed for treatment {}: {}", treatment.getId(), error.getMessage());
                    redirectAttributes.addFlashAttribute("error", "Feedback could not be submitted: " + error.getMessage());
                    return Mono.just("redirect:/feedback");
                });
    }

    @GetMapping("/feedbackSubmitted")
    public String feedbackSubmitted(HttpSession session) {
        User user = (User) session.getAttribute("user");
        Treatment treatment = (Treatment) session.getAttribute("treatment");
        if (user == null || treatment == null || treatment.getStatus() != Treatment.AppointmentStatus.COMPLETED) {
            return "redirect:/dashboard";
        }
        return "feedback-submitted";
    }

    @PostMapping("/registerUser")
    public Mono<String> registerUser(@ModelAttribute User user, RedirectAttributes redirectAttributes) {
        return userService.registerUser(user)
                .map(savedUser -> "redirect:/login")
                .onErrorResume(error -> {
                    redirectAttributes.addFlashAttribute("error", "Registration failed");
                    return Mono.just("redirect:/register");
                });
    }

    @PostMapping("/sendRequest")
    public Mono<String> requestSent(@RequestParam("type") String type, @RequestParam("date") String date,
                                    @RequestParam("time") String time, @RequestParam("note") String note,
                                    Model model, RedirectAttributes redirectAttributes, HttpSession session) {
        User user = (User) session.getAttribute("user");
        if (user == null) {
            model.addAttribute("message", "User not found. Please log in.");
            return Mono.just("redirect:/login");
        }

        Date parsedDate = Date.valueOf(LocalDate.parse(date, DateTimeFormatter.ofPattern("yyyy-MM-dd")));
        Time parsedTime = Time.valueOf(LocalTime.parse(time, DateTimeFormatter.ofPattern("HH:mm")));
        Treatment treatment = new Treatment(user.getId(), type, parsedDate, parsedTime, note,
                Treatment.AppointmentStatus.ACTIVE);

        return userService.requestTreatment(treatment)
                .map(response -> {
                    ApiResponse<Treatment> apiResponse = response.getBody();
                    if (apiResponse == null || apiResponse.getData() == null) {
                        throw new IllegalStateException("The backend did not return the saved treatment");
                    }
                    session.setAttribute("treatment", apiResponse.getData());
                    return "redirect:/treatmentSent";
                })
                .onErrorResume(error -> {
                    LOG.warn("Treatment request failed: {}", error.getMessage());
                    model.addAttribute("message", "Treatment request failed: " + error.getMessage());
                    redirectAttributes.addFlashAttribute("userId", user.getId());
                    return Mono.just("redirect:/dashboard");
                });
    }

    @PostMapping("/respondToTreatment")
    public Mono<String> respondToTreatment(@RequestParam("accepted") boolean accepted,
                                            HttpSession session, Model model) {
        User user = (User) session.getAttribute("user");
        if (user == null) {
            model.addAttribute("error", "Please log in to respond to the treatment request.");
            return Mono.just("redirect:/login");
        }
        Treatment treatment = (Treatment) session.getAttribute("treatment");
        if (treatment == null || treatment.getId() == null) {
            model.addAttribute("error", "No treatment request was found.");
            return Mono.just("redirect:/dashboard");
        }

        return userService.respondToTreatment(treatment.getId(), user.getId(), accepted)
                .flatMap(response -> userService.getTreatment(treatment.getId(), user.getId()))
                .map(response -> {
                    if (response.getBody() != null) {
                        session.setAttribute("treatment", response.getBody());
                    }
                    return "redirect:/treatmentStatus";
                })
                .onErrorResume(error -> {
                    LOG.warn("Patient response failed: {}", error.getMessage());
                    model.addAttribute("message", "Your response could not be submitted: " + error.getMessage());
                    return Mono.just("redirect:/treatmentStatus");
                });
    }


    @GetMapping("/clinic/login")
    public String clinicLoginPage() {
        return "clinic-login";
    }

    @GetMapping("/clinic/dashboard")
    public Mono<String> clinicDashboard(HttpSession session, Model model) {
        if (!isClinicStaff(session)) {
            return Mono.just("redirect:/clinic/login");
        }

        model.addAttribute("clinicAdmin", isClinicAdmin(session));
        model.addAttribute("clinicStaffName", session.getAttribute("clinicStaffDisplayName"));
        return userService.getClinicQueue(clinicActorId(session))
                .map(response -> {
                    model.addAttribute("treatments", response.getBody());
                    return "clinic-dashboard";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not load clinic queue: {}", error.getMessage());
                    model.addAttribute("error", "The clinic queue could not be loaded. Please try again.");
                    return Mono.just("clinic-dashboard");
                });
    }

    @GetMapping("/clinic/admin/staff")
    public Mono<String> clinicStaffAdministration(HttpSession session, Model model) {
        if (!isClinicAdmin(session)) {
            return Mono.just("redirect:/clinic/dashboard");
        }

        return userService.getClinicStaffAccounts(clinicActorId(session))
                .map(response -> {
                    model.addAttribute("staffAccounts", response.getBody() == null ? List.of() : response.getBody());
                    model.addAttribute("clinicStaffName", session.getAttribute("clinicStaffDisplayName"));
                    return "clinic-staff-admin";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not load clinic staff accounts: {}", error.getMessage());
                    model.addAttribute("staffAccounts", List.of());
                    model.addAttribute("error", "Staff accounts could not be loaded. Please try again.");
                    return Mono.just("clinic-staff-admin");
                });
    }

    @PostMapping("/clinic/admin/staff")
    public Mono<String> createClinicStaffAccount(
            @RequestParam String username,
            @RequestParam String displayName,
            @RequestParam String password,
            HttpSession session,
            RedirectAttributes redirectAttributes) {
        if (!isClinicAdmin(session)) {
            return Mono.just("redirect:/clinic/dashboard");
        }

        return userService.createClinicStaffAccount(
                new ClinicStaffCreateRequest(username, displayName, password), clinicActorId(session))
                .map(response -> {
                    redirectAttributes.addFlashAttribute("success", "Clinic staff account created.");
                    return "redirect:/clinic/admin/staff";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not create clinic staff account: {}", error.getMessage());
                    redirectAttributes.addFlashAttribute(
                            "error", "The account could not be created. Check the username and password requirements.");
                    return Mono.just("redirect:/clinic/admin/staff");
                });
    }

    @PostMapping("/clinic/admin/staff/{staffId}/enabled")
    public Mono<String> setClinicStaffEnabled(
            @org.springframework.web.bind.annotation.PathVariable Long staffId,
            @RequestParam boolean enabled,
            HttpSession session,
            RedirectAttributes redirectAttributes) {
        if (!isClinicAdmin(session)) {
            return Mono.just("redirect:/clinic/dashboard");
        }

        return userService.setClinicStaffEnabled(staffId, enabled, clinicActorId(session))
                .map(response -> {
                    if (!enabled) {
                        expireClinicStaffSessions(staffId);
                    }
                    redirectAttributes.addFlashAttribute(
                            "success", enabled ? "Clinic staff account enabled." : "Clinic staff account disabled.");
                    return "redirect:/clinic/admin/staff";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not update clinic staff account {}: {}", staffId, error.getMessage());
                    redirectAttributes.addFlashAttribute("error", "The staff account could not be updated.");
                    return Mono.just("redirect:/clinic/admin/staff");
                });
    }

    @GetMapping("/clinic/treatments/{treatmentId}")
    public Mono<String> clinicTreatment(
            @org.springframework.web.bind.annotation.PathVariable Long treatmentId,
            HttpSession session,
            Model model) {
        if (!isClinicStaff(session)) {
            return Mono.just("redirect:/clinic/login");
        }

        return userService.getClinicTreatment(treatmentId, clinicActorId(session))
                .map(response -> {
                    ClinicTreatmentView treatment = response.getBody();
                    if (treatment == null) {
                        model.addAttribute("error", "Treatment not found.");
                        return "redirect:/clinic/dashboard";
                    }
                    model.addAttribute("treatment", treatment);
                    return "clinic-treatment";
                })
                .onErrorResume(error -> {
                    LOG.warn("Could not load clinic treatment {}: {}", treatmentId, error.getMessage());
                    model.addAttribute("error", "Treatment details could not be loaded.");
                    return Mono.just("redirect:/clinic/dashboard");
                });
    }

    @PostMapping("/clinic/treatments/{treatmentId}/review")
    public Mono<String> clinicReview(
            @org.springframework.web.bind.annotation.PathVariable Long treatmentId,
            @RequestParam boolean approved,
            HttpSession session,
            RedirectAttributes redirectAttributes) {
        if (!isClinicStaff(session)) {
            return Mono.just("redirect:/clinic/login");
        }

        return userService.reviewClinicRequest(treatmentId, approved, clinicActorId(session))
                .map(response -> "redirect:/clinic/treatments/" + treatmentId)
                .onErrorResume(error -> {
                    LOG.warn("Clinic review failed for treatment {}: {}", treatmentId, error.getMessage());
                    redirectAttributes.addFlashAttribute("error", "The clinic review could not be saved: " + error.getMessage());
                    return Mono.just("redirect:/clinic/treatments/" + treatmentId);
                });
    }

    @PostMapping("/clinic/treatments/{treatmentId}/decision")
    public Mono<String> clinicDecision(
            @org.springframework.web.bind.annotation.PathVariable Long treatmentId,
            @RequestParam(required = false) String proposedDate,
            @RequestParam(required = false) String proposedTime,
            @RequestParam(required = false) String comments,
            HttpSession session,
            RedirectAttributes redirectAttributes) {
        if (!isClinicStaff(session)) {
            return Mono.just("redirect:/clinic/login");
        }

        return userService.completeClinicDecision(
                treatmentId, proposedDate, proposedTime, comments, clinicActorId(session))
                .map(response -> "redirect:/clinic/dashboard")
                .onErrorResume(error -> {
                    LOG.warn("Clinic decision failed for treatment {}: {}", treatmentId, error.getMessage());
                    redirectAttributes.addFlashAttribute("error", "The clinic decision could not be saved: " + error.getMessage());
                    return Mono.just("redirect:/clinic/treatments/" + treatmentId);
                });
    }

    private Long clinicActorId(HttpSession session) {
        Object actorId = session.getAttribute("clinicStaffId");
        if (!(actorId instanceof Number number)) {
            throw new IllegalStateException("Clinic staff identity is missing from the authenticated session");
        }
        return number.longValue();
    }

    private boolean isClinicStaff(HttpSession session) {
        return Boolean.TRUE.equals(session.getAttribute("clinicStaffAuthenticated"));
    }

    private boolean isClinicAdmin(HttpSession session) {
        return "CLINIC_ADMIN".equals(session.getAttribute("clinicStaffRole"));
    }

    private void expireClinicStaffSessions(Long staffId) {
        for (Object principal : sessionRegistry.getAllPrincipals()) {
            if (principal instanceof ClinicStaffPrincipal staff && staffId.equals(staff.id())) {
                for (SessionInformation session : sessionRegistry.getAllSessions(principal, false)) {
                    session.expireNow();
                }
            }
        }
    }

    private void addTreatmentDetails(Model model, User user, Treatment treatment) {
        model.addAttribute("userName", user.getUserName());
        model.addAttribute("userId", user.getId());
        model.addAttribute("tid", treatment.getId());
        model.addAttribute("id", treatment.getUserId());
        model.addAttribute("type", treatment.getType());
        model.addAttribute("date", treatment.getDate());
        model.addAttribute("time", treatment.getTime());
        model.addAttribute("notes", treatment.getNotes());
        model.addAttribute("note", treatment.getNotes());
        model.addAttribute("comment", treatment.getClinicComments());
        model.addAttribute("status", treatment.getStatus() == null ? null : treatment.getStatus().name());
    }

    private String statusMessage(Treatment treatment) {
        if (treatment.getStatus() == null) return "Your request has been submitted.";
        return switch (treatment.getStatus()) {
            case ACTIVE -> "Your request has been submitted and is awaiting clinic review.";
            case AWAITING_CLINIC_DECISION -> "The clinic is preparing its decision.";
            case AWAITING_PATIENT_RESPONSE -> "The clinic has responded. Please review the proposed appointment.";
            case CONFIRMED -> "You accepted the appointment. It is confirmed.";
            case CANCELED -> "The appointment request was declined or canceled.";
            case COMPLETED -> "The appointment workflow has been completed.";
        };
    }
}
