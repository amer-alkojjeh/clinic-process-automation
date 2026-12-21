package io.camunda.server.clinic.service;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Currency;
import java.util.Locale;

@Component
public class DemoPricingPolicy {
    public record Quote(String currency, BigDecimal subtotal, BigDecimal discountRate,
                        BigDecimal discountAmount, BigDecimal total) { }

    private final String currency;
    private final BigDecimal basePrice;
    private final BigDecimal discountRate;

    public DemoPricingPolicy(
            @Value("${clinic.checkout.demo-base-price}") String basePrice,
            @Value("${clinic.checkout.demo-discount-rate}") String discountRate,
            @Value("${clinic.checkout.demo-currency}") String currency) {
        if (currency == null || currency.isBlank())
            throw new IllegalArgumentException("A demonstration currency must be supplied");
        this.currency = Currency.getInstance(currency.toUpperCase(Locale.ROOT)).getCurrencyCode();
        this.basePrice = new BigDecimal(basePrice).setScale(2, RoundingMode.UNNECESSARY);
        this.discountRate = new BigDecimal(discountRate).setScale(4, RoundingMode.UNNECESSARY);
        if (this.basePrice.signum() < 0 || this.discountRate.signum() < 0
                || this.discountRate.compareTo(BigDecimal.ONE) > 0)
            throw new IllegalArgumentException("Invalid demonstration pricing configuration");
    }

    public Quote quote() {
        BigDecimal discount = basePrice.multiply(discountRate).setScale(2, RoundingMode.HALF_UP);
        return new Quote(currency, basePrice, discountRate, discount, basePrice.subtract(discount));
    }
}
