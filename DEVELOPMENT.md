# Development documentation

This package has two active branches:
- `mainline` -- For active development. This branch is not intended to be consumed by other packages. Any commit to this branch may break APIs, dependencies, and so on, and thus break any consumer without notice.
- `release` -- The official release of the package intended for consumers. Any breaking releases will be accompanied with an increase to this package's interface version.

## Build and Install the Plugin, Submitter, and Adapter

> **Tip:** If you're using an AI coding agent, you can run the `ue-dev-setup` skill to automate the entire dev environment setup. Just ask: *"use ue-dev-setup skill to setup this computer"*.
>
> For major features or significant refactors, use the `ue-design` skill to create a structured design doc before writing code. Just ask: *"use ue-design skill to design a feature"*.

Full instructions for building and installing these packages and the necessary dependencies to act as a submitter and/or worker can be found in the [Submitter installation](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-installation) and [Customer-managed fleet (CMF) worker setup](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-cmf-worker-setup) sections of the user guide.  Use the "mainline" branch for development rather than "release", and if you plan on submitting pull requests work out of [a fork](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/blob/mainline/CONTRIBUTING.md#contributing-via-pull-requests).


## Build / Test / Release

### Build the python packages

```bash
hatch build
```

### Run tests

```bash
hatch run test
```

### Dependency bundle smoke test

The Dependency bundle smoke test PR workflow runs the real `depsBundle.py`
bundler on Windows, then checks imports from the extracted dependency zip in
Python 3.9, 3.10, and 3.11. The checks cover the Deadline client, AWS SDK, console
sign-in, native extensions, and Perforce (`P4`/`P4API`). No Unreal installation or
AWS credentials are required.

The workflow uses the shared
[`reusable_dependency_bundle_smoke.yml`](https://github.com/aws-deadline/.github/blob/mainline/.github/workflows/reusable_dependency_bundle_smoke.yml).
Keep its Python versions aligned with `SUPPORTED_PYTHON_VERSIONS` in
`depsBundle.py`. To build the same zip locally, run `python depsBundle.py` from
the repository root in a Windows Python 3.13 environment with `pip` installed.
The zip is written to `dependency_bundle/`.

### Run E2E tests

End to end tests validate a more complete render job workflow than our unit tests.  They create associated test resouces and attempt to submit and run jobs locally.

```bash
hatch run e2e -s
```

### Run linting

```bash
hatch run lint
```

### Run formatting

```bash
hatch run fmt
```

### Run tests for all supported Python versions

```bash
hatch run all:test
```

### Testing C++ Changes

When making C++ changes before testing you'll need to rebuild and copy your modified plugin to your Unreal plugins folder following [these steps](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-build-plugin) OR run the end to end tests (hatch run e2e -s) which builds and install both the C++ and python code.


### Testing Python Changes

When making changes to the Python submitter you'll need to rebuild and install your .whl file, adjusting paths to your local installation.
Unreal Engine 5.9 and later ship their Python under a Python version directory (`Engine\Binaries\ThirdParty\Python3\3.13\Win64\python`);
5.8 and earlier use `Engine\Binaries\ThirdParty\Python3\Win64\python`, as in this 5.5 example:

```
// Install hatch if not yet installed
pip install hatch
hatch build
"C:\Program Files\Epic Games\UE_5.5\Engine\Binaries\ThirdParty\Python3\Win64\python" -m pip install "dist\deadline_cloud_for_unreal_engine-0.2.2.post21-py3-none-any.whl[console]" --target "C:\Program Files\Epic Games\UE_5.5\Engine\Plugins\UnrealDeadlineCloudService\Content\Python\libraries"
```

When making adaptor changes, the same .whl can either be transferred to your worker or built on the worker off the same changes.

Install the .whl on the worker with:

// Note we're installing the Adaptor to the global pip install which should be found on our path rather than our Unreal plugin.
pip install ./path/to/my-file.whl


### Running Unreal Spec Tests

The Deadline Cloud plugin's Unreal Automation Tests can be run from within Unreal Engine.

#### One-Time Setup
Before running the Deadline Cloud plugin's Unreal Automation Tests for the first time, you need to enable the following plugins in your Unreal Engine project:

- Automation Driver Tests
- Automation Utilities
- Python Automation Tests

#### Running the Tests
Once the required plugins are enabled, follow the steps below to run the tests:

1. Install the deadline-cloud-for-unreal-engine plugin with --test to include test content:
   
   `python scripts/build_plugin.py --install --test`
   
2. Launch Unreal Engine and click on "Tools" on the menu bar
3. Click on "Test Automation" under the AUTOMATION category
4. In the "Session Frontend" popup window, open the "Automation" tab
5. Search for "Deadline" and select all tests under "DeadlineCloud"
6. Click the ">" button to run the tests


## Submit a test render

To test out any significant changes it's useful to submit a test render following [Submitting a test render](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-test-render)

## Building the docs

1. Install python requirements for building Sphinx documentation
   ```
   pip install -r requirements-docs.txt
   ```
2. Build and install the **deadline-cloud-for-unreal** package in the python that you use to build the docs
   ```
   cd .\path\to\deadline-cloud\for-unreal
   python -m build
   python -m pip install dist/deadline_cloud_for_unreal-*-py3-none-any.whl
   ```
3. Go to the "docs" folder
   ```
   cd docs
   ```

4. Run documentation building
   ```
   make.bat html
   ```
   
5. Generated documentation will be placed at *docs/build/html* folder.
   You can visit the "Home" page of the docs by opening the **index.html** file

## Troubleshooting

### Credential Configuration Errors

Error: No valid credentials for ### available.

Root Cause: Misconfigured "Run as user" in the queue

Solution: 
   - **Non-E2E tests**: Configure Windows user credentials following the [Manage access to Windows job user secrets](https://docs.aws.amazon.com/deadline-cloud/latest/developerguide/manage-access-windows-secrets.html) guide

   - **E2E tests**: Set the E2E test queue "Run as user" to "Worker agent user"

### CloudWatch Logs Permission Errors

Error: An error occurred (ResourceNotFoundException) when calling the PutLogEvents operation: The specified log stream does not exist. 

Root Cause: The "Run as user" role lacks proper CloudWatch Logs permissions.

Solution: 
   -  **Non-E2E tests**: Ensure the "Run as user" role has the following permissions.
   - **E2E tests**: E2E tests use `BealineTaskExecutionRole` role. Ensure the `BealineTaskExecutionRole` IAM role includes the following permissions.
```
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogGroups",
        "logs:DescribeLogStreams",
        "logs:GetLogEvents"
      ],
      "Resource": "arn:aws:logs:*:*:log-group:/aws/deadline/*"
    }
  ]
}
```

### Unreal Engine Version Mismatch

Error: The package '/Temp/UnrealDeadlineCloudService/RenderJobManifests/###' was saved with an older version which is not backwards compatible with the current process

Root Cause: Version mismatch between the Unreal Engine version used to submit the job and the version running on the worker node.

Solutions:
   - Resubmit the job using the Unreal Engine version that matches the worker node. On Service Managed Fleets - Ensure the Conda package version selected matches your project's version of Unreal Engine
   - Install the correct Unreal Engine version on the worker node and update environment variables to match the job's Unreal Engine version

### Build Fails Because Repository Was Downloaded as a Zip Instead of Cloned

Root Cause: The repository was downloaded as a zip archive from GitHub (e.g. "Download ZIP") instead of being cloned with `git`. GitHub zip downloads do not include the `.git` folder, which `setuptools-scm` requires to determine the package version.

Running `hatch build` directly will show:
```
LookupError: Error getting the version from source `vcs`: setuptools-scm was unable to detect version for <path>.

Make sure you're either building from a fully intact git repository or PyPI tarballs. Most other sources (such as GitHub's tarballs, a git checkout without the .git folder) don't contain the necessary metadata and will not work.
```

Running `scripts/build_plugin.py` will show:
```
subprocess.CalledProcessError: Command '['hatch', 'build']' returned non-zero exit status 1.
```

Solution: Clone the repository using `git clone` instead of downloading the zip:
```bash
git clone https://github.com/aws-deadline/deadline-cloud-for-unreal-engine.git
```

### Missing Deadline Cloud Job Submission Configuration in Movie Render Queue

Issue: When launching Movie Render Queue, Deadline Cloud job submission configurations are not visible.

Root Cause: Movie Render Pipeline project settings were not properly configured.

Solution: Configure Movie Render Pipeline settings as described in [Submitting a test render](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-test-render):
   - Under "Edit"/"Project Settings" search for the "Movie Render Pipeline" section
     - For "Default Remote Executor", select "MoviePipelineDeadlineCloudRemoteExecutor"
     - For "Default Executor Job", select "MoviePipelineDeadlineCloudExecutorJob"
     - Under "Default Job Settings Classes", click add icon, and add "DeadlineCloudRenderStepSetting"

### `ModuleNotFoundError: No module named 'deadline.job_attachments'`

Error: A Python import of any code path that touches `deadline.job_attachments` fails with the same one-line signature regardless of caller:
```
ModuleNotFoundError: No module named 'deadline.job_attachments'
```

The full traceback varies by what triggered the import — common variants are:

- **Worker agent service fails to start** (host stays offline). The traceback ends in `deadline_worker_agent\log_messages.py` doing `from deadline.job_attachments import version as deadline_job_attach_version`. The agent never reaches the point of polling the fleet, so the host shows up as offline / unreachable.
- **Worker agent starts but render tasks fail** before the Unreal adaptor runs. The traceback comes from the adaptor or the agent's session-startup path importing `deadline.client.config`, which transitively loads `deadline.job_attachments.models`. Tasks fail with a worker-side import error and are retried until the queue gives up.
- **Contributor running `hatch run e2e -s` or `hatch run test`**. The traceback comes from `test\end_to_end\conftest.py` or any other test module importing `deadline.client.config`. Pytest fails at collection time.

Root Cause: Starting with [`deadline`](https://github.com/aws-deadline/deadline-cloud) 0.57, `job_attachments` was carved out into a separately-published distribution: [`deadline-job-attachments`](https://github.com/aws-deadline/deadline-cloud-job-attachments). The import path stayed the same (`deadline.job_attachments`) via PEP 420 namespace packaging, but the files now live in a different installed distribution. The two distributions install side by side into the same `deadline/` namespace; if either is missing, imports of the missing half fail.

Solution:

1. On the affected host (or in the affected hatch env), confirm the missing distribution:
```
python -m pip list | findstr /B deadline       # cmd
python -m pip list | Select-String "^deadline" # PowerShell
```
You should see entries for both `deadline` and `deadline-job-attachments`. If only `deadline` is present, this is the bug.

2. Install the missing distribution and verify the import resolves:
```
python -m pip install deadline-job-attachments
python -c "from deadline.job_attachments.models import FileConflictResolution; print('ok')"
```

3. On a CMF worker, restart the worker agent service so it picks up the repaired environment:
```
net stop  DeadlineWorker
net start DeadlineWorker
```
(Service name may vary; check `services.msc`. After the restart, monitor a few task assignments to confirm imports succeed.)

4. For contributor hatch envs in a generally inconsistent state (multiple stale upgrades), prune and recreate:
```
hatch env prune
hatch run e2e -s
```
