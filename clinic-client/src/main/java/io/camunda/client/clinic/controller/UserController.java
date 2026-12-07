package io.camunda.client.clinic.controller;

import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.Treatment;
import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import jakarta.servlet.http.HttpSession;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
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

@Controller
public class UserController {

    private static final Logger LOG = LoggerFactory.getLogger(UserController.class);
    private final UserService userService;

    public UserController(UserService userService) {
        this.userService = userService;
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
        return Mono.just("dashboard");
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

    @PostMapping("/registerUser")
    public Mono<String> registerUser(@ModelAttribute User user, RedirectAttributes redirectAttributes) {
        return userService.registerUser(user)
                .map(savedUser -> "redirect:/login")
                .onErrorResume(error -> {
                    redirectAttributes.addFlashAttribute("error", "Registration failed");
                    return Mono.just("redirect:/register");
                });
    }

    @PostMapping("/loginUser")
    public Mono<String> loginUser(@RequestParam String email, @RequestParam String password,
                                  Model model, HttpSession session) {
        User user = new User(email, password);
        return userService.loginUser(user)
                .flatMap(response -> {
                    if (response.getStatusCode() != HttpStatus.OK || response.getBody() == null) {
                        model.addAttribute("error", "Login failed: User not authenticated");
                        return Mono.just("redirect:/login");
                    }
                    ApiResponse<User> apiResponse = response.getBody();
                    session.setAttribute("user", apiResponse.getData());
                    LOG.debug("Patient process instance ID: {}", apiResponse.getProcessInstanceId());
                    return Mono.just("redirect:/dashboard");
                })
                .onErrorResume(ex -> {
                    model.addAttribute("message", "Login service unavailable. Please try again later.");
                    return Mono.just("redirect:/login");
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
