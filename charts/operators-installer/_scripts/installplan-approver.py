#!/usr/bin/python

import os
import installplan_utils

NAMESPACE_NAME = os.getenv("NAMESPACE") or installplan_utils.error_and_exit(
    "env is missing expected value: NAMESPACE", 2
)
SUBSCRIPTION_NAME = os.getenv("SUBSCRIPTION") or installplan_utils.error_and_exit(
    "env is missing expected value: SUBSCRIPTION", 2
)
CSV = os.getenv("CSV") or installplan_utils.error_and_exit(
    "env is missing expected value: CSV", 2
)
INSTALLPLAN_WAIT_LOOP_INSIDE_JOB = (
    os.getenv("INSTALLPLAN_WAIT_LOOP_INSIDE_JOB", "false").lower() == "true"
)
INSTALLPLAN_RETRIES = int(
    os.getenv("INSTALLPLAN_RETRIES", "10")
)
INSTALLPLAN_ACTIVE_DEADLINE_SECONDS = int(
    os.getenv("INSTALLPLAN_ACTIVE_DEADLINE_SECONDS", "0")
)
UPGRADE_CHAIN = [csv for csv in os.getenv("UPGRADE_CHAIN", "").split(",") if csv]

# Exit code for a step that upgradeChain does not allow, the Job does not retry it (podFailurePolicy)
NOT_ALLOWED = 3


def upgrade_chain_ready():
    """True if CSV may be installed now, False if the installed CSV is not running yet. Exits if it is not the next step."""
    subscription = installplan_utils.get_subscription(SUBSCRIPTION_NAME)
    # a waiting Job can outlive a change of csv or upgradeChain, it must not approve what nobody asks for anymore
    wanted = str(subscription.model.metadata.annotations["operators-installer/upgrade-chain"])
    if wanted.split(",")[1:] != [CSV] + UPGRADE_CHAIN:
        installplan_utils.error_and_exit(
            "csv or upgradeChain was changed, nothing approved", NOT_ALLOWED
        )

    installed_csv = subscription.model.status.installedCSV
    if not installed_csv:
        return True
    if installed_csv == CSV:
        installplan_utils.success_and_exit(f"{CSV} is already installed")

    next_csv = dict(zip(UPGRADE_CHAIN, UPGRADE_CHAIN[1:])).get(installed_csv)
    if next_csv != CSV:
        installplan_utils.error_and_exit(
            f"upgradeChain does not allow {installed_csv} -> {CSV}, "
            f"the next step is: {next_csv or 'none, it is the last entry or not in the list'}",
            NOT_ALLOWED,
        )

    # OLM reports a CSV as installed as soon as it exists, so check that it is running
    csv = installplan_utils.get_csv(installed_csv)
    phase = csv.model.status.phase if csv else "not found"
    print(f"\t- Installed CSV ({installed_csv}) phase: {phase}")
    return phase == "Succeeded"


def get_target_installplan():
    if UPGRADE_CHAIN and not upgrade_chain_ready():
        return None
    return installplan_utils.get_installplan(NAMESPACE_NAME, CSV, subscription_uid)


print()
print("********************************************************************")
print("* START InstallPlan approver")
print(f"*\t- NAMESPACE_NAME: {NAMESPACE_NAME}")
print(f"*\t- SUBSCRIPTION_NAME: {SUBSCRIPTION_NAME}")
print(f"*\t- CSV: {CSV}")
print(f"*\t- UPGRADE_CHAIN: {UPGRADE_CHAIN}")
print(
    f"*\t- INSTALLPLAN_WAIT_LOOP_INSIDE_JOB: "
    f"{INSTALLPLAN_WAIT_LOOP_INSIDE_JOB}"
)
if INSTALLPLAN_WAIT_LOOP_INSIDE_JOB:
    print(f"*\t- INSTALLPLAN_RETRIES: {INSTALLPLAN_RETRIES}")
    print(
        f"*\t- INSTALLPLAN_ACTIVE_DEADLINE_SECONDS: "
        f"{INSTALLPLAN_ACTIVE_DEADLINE_SECONDS}"
    )
print("********************************************************************")

# find the subscription uid
print()
print(f"Get Subscription ({SUBSCRIPTION_NAME}) UID")
subscription_uid = installplan_utils.get_subscription_uid(SUBSCRIPTION_NAME)
print(f"\t- Subscription ({SUBSCRIPTION_NAME}) UID: {subscription_uid}")

# if found subscription uid find InstallPlan for given CSV with owner of the given subscription
# else error
if subscription_uid:
    # find the InstallPlan that has expected owner subscription id and expected target CSV name
    # NOTE: if more then one InstallPlan matches, choose the first one
    print(
        f"Find InstallPlan in Namespace ({NAMESPACE_NAME}) for CSV ({CSV}) with Subscription ({subscription_uid}) owner"
    )
    if INSTALLPLAN_WAIT_LOOP_INSIDE_JOB:
        target_installplan = installplan_utils.wait_for_installplan(
            get_target_installplan,
            INSTALLPLAN_RETRIES,
            INSTALLPLAN_ACTIVE_DEADLINE_SECONDS,
        )
    else:
        target_installplan = get_target_installplan()

    # if found target InstallPlan, approve it, and success exit
    # else fail
    if target_installplan:
        print(f"\t- Found InstallPlan: {target_installplan.model.metadata.name}")
        installplan_approved = installplan_utils.approve_installplan(target_installplan)
        if installplan_approved:
            installplan_utils.success_and_exit(
                "InstallPlan ({target_installplan}) approved"
            )
        else:
            installplan_utils.error_and_exit(
                "ERROR: Failed to approve InstallPlan ({target_installplan})"
                + "\nThis is typically an unrecoverable error due to an API call issue."
                + "\nUnknown resolution at this time, more examples needed, please submit issue with any details"
            )
    else:
        installplan_utils.error_and_exit(
            f"Could not find InstallPlan for CSV ({CSV}) "
            f"with Subscription ({SUBSCRIPTION_NAME}) "
            f"({subscription_uid}) owner."
            + "\nThis can happen if the InstallPlan wasn't created yet, "
            "the installed CSV isn't running yet (upgradeChain only) "
            "or no valid upgrade path exists between the current CSV "
            "and target CSV.",
            1,
        )
else:
    installplan_utils.error_and_exit(
        f"ERROR: Failed to get Subscription ({SUBSCRIPTION_NAME}) UID. This really shouldn't happen."
    )
