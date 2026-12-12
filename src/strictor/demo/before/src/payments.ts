import { stripe } from "./stripe";
import { logger } from "./logger";

export async function chargeCustomer(customerId: string, amountCents: number) {
  const customer = await stripe.customers.retrieve(customerId);
  console.log("charging", customerId);
  return stripe.charges.create({ amount: amountCents, currency: "usd", customer: customer.id });
}

export async function refundCharge(chargeId: string) {
  logger.info({ chargeId }, "refunding charge");
  return stripe.refunds.create({ charge: chargeId });
}
