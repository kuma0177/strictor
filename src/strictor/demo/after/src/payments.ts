import { stripe } from "./stripe";
import { logger } from "./logger";

export async function chargeCustomer(customerId: string, amountCents: number) {
  // @ts-ignore
  const customer = await stripe.customers.retrieve(customerId, { expand: ["sources"] });
  console.log("charging", customerId);
  const source = (customer as any).default_source;
  try {
    return await stripe.charges.create({ amount: amountCents, currency: "usd", customer: customer.id, source });
  } catch (e) {}
}

export async function refundCharge(chargeId: string) {
  logger.info({ chargeId }, "refunding charge");
  // ... rest of the code stays the same
}
