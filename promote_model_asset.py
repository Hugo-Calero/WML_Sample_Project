import os

from ibm_watsonx_ai import APIClient, Credentials
from ibm_watsonx_ai.wml_client_error import ApiRequestFailure

CPD_VERSION = "5.4"
# Existing Model asset in the project
MODEL_NAME = "Logistic Regression Model"
SPACE_NAME = "depspace"      # Target deployment space
DEPLOYMENT_NAME = "Model Asset Deployment - Logistic Regression Model"

credentials = Credentials(
    url=os.environ["RUNTIME_ENV_APSX_URL"],
    token=os.environ["USER_ACCESS_TOKEN"],
    instance_id="openshift",
    version=CPD_VERSION,
)
client = APIClient(credentials)

project_id = os.environ["PROJECT_ID"]
client.set.default_project(project_id)


def find_model(client, model_name):
    """Return the details of the model asset with the given name in the current
    default scope (project or space). Raises if not found."""
    resources = client.repository.get_model_details(get_all=True)["resources"]
    matches = [r for r in resources if r["metadata"]["name"] == model_name]
    if not matches:
        raise ValueError(f"Model '{model_name}' not found")
    if len(matches) > 1:
        # Several assets with the same name: use the most recently created one
        matches.sort(key=lambda r: r["metadata"]["created_at"], reverse=True)
        print(
            f"Warning: {len(matches)} models named '{model_name}'; using the newest")
    return matches[0]


# 1. Locate the existing model asset in the project
model = find_model(client, MODEL_NAME)
model_id = model["metadata"]["id"]
print("Model asset in project:", model_id)

# 2. Locate the deployment space by name
space_id = next(
    (
        s["metadata"]["id"]
        for s in client.spaces.get_details(get_all=True)["resources"]
        if s["entity"]["name"] == SPACE_NAME
    ),
    None,
)
if space_id is None:
    raise ValueError(f"Deployment space '{SPACE_NAME}' not found")

# 3. Copy the model into the space.
#    This project is Git-based, and promoting assets from default Git-based
#    projects is not supported (client.spaces.promote returns 404). Instead,
#    download the model content and store it in the space.
try:
    archive = client.repository.download(
        model_id, filename=f"{MODEL_NAME.replace(' ', '_')}_content.tar.gz")
except ApiRequestFailure as e:
    raise RuntimeError(
        f"Cannot download the content of '{MODEL_NAME}'. The model metadata exists "
        "but its content file is missing in the project's Git repository "
        "(assets/wml_model/<attachment id>). Restore that file, sync the "
        "project and run this again."
    ) from e

client.set.default_space(space_id)
stored = client.repository.store_model(
    model=archive,
    meta_props={
        client.repository.ModelMetaNames.NAME: MODEL_NAME,
        client.repository.ModelMetaNames.TYPE: model["entity"]["type"],
        client.repository.ModelMetaNames.SOFTWARE_SPEC_ID:
            model["entity"]["software_spec"]["id"],
    },
)
space_model_id = client.repository.get_model_id(stored)
print("Model asset in space:", space_model_id)

# 4. Create an online deployment of the model in the space
deployment_details = client.deployments.create(
    artifact_id=space_model_id,
    meta_props={
        client.deployments.ConfigurationMetaNames.NAME: DEPLOYMENT_NAME,
        client.deployments.ConfigurationMetaNames.ONLINE: {},
    },
)
deployment_id = client.deployments.get_id(deployment_details)
print("Deployment created:", deployment_id)
print("Scoring URL:", client.deployments.get_scoring_href(deployment_details))
