## 1.3.0 (2026-12-19)

### BREAKING CHANGES
* The bundled render job templates now set the default `CondaPackages` to `unrealengine-openjd=1.*.*` instead of `0.7.*`, so service-managed fleets install the current 1.x adaptor and its fixes. The 1.x adaptor does not accept the old `chunk_size`/`chunk_id` run-data keys. If your jobs still rely on them, update the jobs or pin `CondaPackages` back to `unrealengine-openjd=0.7.*`. (#461)

### Bug Fixes
* On Unreal Engine 5.9, the adaptor client inside the editor no longer fails to start with `DLL load failed while importing win32file`. When the adaptor's pywin32 doesn't match the engine's Python version, the client now loads the plugin's own pywin32 instead. (#459)
* `build_plugin.py --install` now finds Unreal Engine 5.9's bundled Python in its new versioned folder (`Python3/<version>/Win64`). Before, it failed with "Could not find Python executable". (#455)
* `build_plugin.py` now also finds Unreal Engine installs in the user profile (`~\Epic Games`), where newer Epic Games Launcher installers put them by default. You no longer need `UE_INSTALL_ROOT` or `--engine-root` for these installs. If a version is installed in both locations, the Program Files copy is used. (#458)
* `build_plugin.py` now picks the latest Unreal Engine install by numeric version. Before, it could choose an older version (for example, 5.8 over 5.10) or fail to find the engine. It also now skips `UE_` folders whose names aren't version numbers. (#453)
## 1.2.0 (2026-12-03)

### Bug Fixes
* Fixed the Unreal adaptor stalling for a long time, sometimes over a minute, on very long lines of Unreal output. Unreal 5.4 prints one such line on a fresh worker when a shader map isn't in the derived data cache. On Windows, this stall could make `daemon start` fail with a pipe error. (#444)
* Now requires `deadline` >= 0.61.0. This fixes a `TypeError` when submitting jobs with job attachments, and when running `deadline job download-output`, `download-input` or the `deadline manifest` commands, if the service returns new queue job attachment settings. (#448)
## 1.1.3 (2026-11-23)

### Bug Fixes
* Fixed the farm list in the plugin settings showing up empty for users who can reach a farm only through queue or fleet membership. These farms now appear in the list, and the farm ID is shown when no display name is available. The plugin now requires deadline 0.60.12 or later. (#439)
## 1.1.2 (2026-11-16)

### Bug Fixes
* Render task progress is now based on Movie Render Queue's own job progress, not on engine ticks. Before this fix, progress could hit 100% partway through a render when temporal samples or warm-up frames were used. It could also stay low and then jump straight to 100% on jobs that render one shot per task. (#435)
## 1.1.1 (2026-10-22)

### Bug Fixes
* After a plugin upgrade, saved Movie Render Queue jobs and the presets they reference no longer keep outdated job parameter definitions. You now get one prompt per queue to update them. Saved values are kept when a parameter's name and type still match, new parameters are added, and obsolete ones are removed. Each parameter also has a new reset control that restores the current template default. Submission is blocked if a required update hasn't been finished. (#427)
* In Job Template Overrides and job presets, dropdown parameters such as IgnorePlugins and SubmitMode now show the template's choices as a dropdown instead of a plain text field. Selected values are saved, including empty choices. (#420)
* Jobs no longer fail at submission with "Parameter SubmitMode value (None) not in allowedValues". Job parameters you haven't set are now written with their template default instead of null. (#411)
## 1.1.0 (2026-09-22)

### Features
* Added an "ignore plugins" submit option, allowing you to exclude specific plugins during job submission. This setting is also applied after MRQ overrides. (#392)

### Bug Fixes
* MRQ submission now properly validates job eligibility — disabled MRQ jobs are skipped, unpopulated shot-based MRQ jobs are ignored, and frame eligibility is validated before submission. (#397)
* Disabled MRQ jobs are now correctly skipped during submission instead of being included. (#391)
* Fixed an issue where AWS Console sign-in credentials failed to authenticate in the submitter. The minimum `deadline` dependency has been raised to 0.60.4 (with the `console` extra) and a loadable `awscrt` is now shipped, ensuring credentials work correctly. (#395)
## 1.0.0 (2026-09-11)

### BREAKING CHANGES
* The Unreal adaptor no longer supports the legacy `chunk_size` and `chunk_id` run-data keys. If you have legacy job templates or saved job bundles that use these keys, you must update them to use `shots_per_task` and `task_index` instead. (#384)

### Bug Fixes
* Adaptor and submitter error telemetry now includes sanitized stack traces, and events are grouped by the operation that raised them, so failures can be diagnosed from telemetry alone. (#380)
## 0.7.2 (2026-08-26)

### Features
* Added support for Unreal Engine 5.8. (#360)
* Added Unreal profiling output support, allowing users to capture and output profiling data from Unreal render jobs. (#371)
* Pre-GUI submission hooks now run from the Unreal C++ Details panels (data-asset editor and Movie Render Queue Preset Overrides panel), allowing hooks to pre-populate job settings without a Qt submit dialog. This requires `deadline-cloud` 0.60.1 or later. (#336)

### Bug Fixes
* Updated the default build and generated job host requirements to target Unreal Engine 5.8 on Windows, matching the supported worker platform. (#377)
## 0.7.1 (2026-07-29)

### Features
* Updated the default `CondaPackages` adaptor pin in render job templates from `unrealengine-openjd=0.6.*` to `0.7.*`, so Service-Managed Fleets install the 0.7.x adaptor by default. The 0.7.x adaptor continues to accept both legacy (`chunk_size`/`chunk_id`) and current (`shots_per_task`/`task_index`) run-data keys. (#343)
* Added OpenJD TASK_CHUNKING dynamic chunking support as a third chunking mode alongside shot-based (ShotsPerTask) and frame-based (FramesPerTask) modes. Chunk boundaries are now computed by Deadline Cloud at dispatch time, enabling scheduler-level task chunking via the OpenJD TASK_CHUNKING extension. (#353)

### Bug Fixes
* The submitter now raises a validation error when a selected dynamic chunking template cannot derive Frames because its MRQ job or level sequence is missing, instead of deferring the error to OpenJD validation. (#355)
* Added timeouts to the adaptor environment's onEnter and onExit actions so the worker agent will enforce a timeout if the adaptor daemon start or stop gets stuck. (#347)
## 0.7.0 (2026-07-16)

### BREAKING CHANGES
* The render partitioning parameters have been renamed: `ChunkSize` is now `ShotsPerTask` and `ChunkId` is now `TaskIndex`. The corresponding run_data keys changed from `chunk_size`/`chunk_id` to `shots_per_task`/`task_index`. Adaptors from Phase 1+ accept both legacy and new keys, so existing workers will continue to function, but newly submitted jobs will use the new names. (#338)
* The minimum required version of `deadline-cloud` has been raised from 0.57 to 0.59, and `openjd-model` from 0.9.0 to 0.10.0. Users must update these dependencies to continue using the plugin. (#330)

### Features
* Added a `SubmitMode` parameter to the Perforce render job template that can push render outputs into Perforce as part of the job. Set it to `submit` to aggregate all render task outputs into a single changelist and submit, or `shelve` to leave the aggregate changelist shelved for review. The default (empty string) preserves existing behavior with Job Attachments only. (#337)
## 0.6.10 (2026-06-25)

### Features
* The adaptor now accepts the new render partitioning parameter names (`shots_per_task` and `task_index`) while maintaining backwards compatibility with the legacy names (`chunk_size` and `chunk_id`). (#324)
* The default Conda channel for render job templates is now `deadline-cloud-v2`, with `deadline-cloud` retained as a fallback. Jobs will automatically prefer packages from the newer channel. (#323)

### Bug Fixes
* Fixed an issue where persistent Perforce workspaces with a changed Root directory would incorrectly report files as up-to-date, causing Unreal Engine to fail loading assets. Also optimized dependency sync to avoid redundantly syncing files on every launch. (#321)
* The `build_plugin.py` script no longer requires `psutil` as a dependency; it now uses native Windows commands to detect running Unreal Editor processes. (#316)
## 0.6.9 (2026-05-26)

### Features
* A default `UnrealAdaptor.json` configuration file is now shipped with the package, setting log_level to DEBUG for verbose adaptor logs by default. (#300)
* The submitter now notifies you when a newer version of the submitter plugin is available. (#274)
* Added UE 5.4/5.5 compatibility by replacing UE 5.6+ MinWidth call and converting lambdas to TFunction in DeadlineCloudDetailsWidgetsHelper. (#295)

### Bug Fixes
* Fixed PermissionError on multi-user Unreal worker hosts caused by the per-adaptor JSON config file being permanently locked to the SID of whichever account first created it. Bumped minimum openjd-adaptor-runtime to 0.9.4. (#302)
* Fixed a crash in the adaptor when `LevelSequence` is None during `get_frame_range()`. The adaptor now falls back to the MRQ custom playback range in chunked renders instead of crashing with a NoneType error. (#298)
* Added `{task_index}` token to MRQ FileNameFormat for chunked renders. Previously, when rendering video containers (e.g. .mov) across multiple Deadline tasks, each task would overwrite the same output file. Now each task produces a uniquely named file. (#299)
* Fixed silent plugin initialization failure where `MoviePipelineDeadlineCloudRemoteExecutor` would disappear due to an outdated `typing_extensions` cached by UE's PipInstall. The plugin now pins `typing_extensions>=4.14.1` and uses targeted `sys.path` insertion. (#294)
* Fixed an issue where pip would not upgrade deadline and worker-agent dependencies during install. The installer now uses `--force-reinstall` for the UE plugin target and `--upgrade --upgrade-strategy eager` for global Python and worker-agent installs. (#290)
* The installer now auto-detects and installs FAB/Marketplace plugins automatically. (#286)
## 0.6.8 (2026-04-14)


### Bug Fixes
* **workflow**: Use centralized build-python-version for PublishToPyPI (#280) ([`9e011f3`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/9e011f3))


## 0.6.7 (2026-04-14)


### Bug Fixes
* **pipeline**: Use hatch built-in build command in publish script (#281) ([`8c8089e`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/8c8089ebe009713a13ff473dea72978e180cb2bb))


## 0.6.6 (2026-04-13)


### Features
* Adding persistent perforce workspace support (#273) ([`663e5dd`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/663e5dd2cb6fa5a16dfa1939e402d99c5448537e))
* Add amount and attributes name UI validation (#254) ([`d34587b`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/d34587bc43c0340e6600e0bdbf2f9ad6714b3446))
* Custom Host Requirements (#232) ([`39db954`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/39db9541bbc3a8b7260aebef00bd8b9217b5a5db))

### Bug Fixes
* Job attachment file and folder picker should be enabled (#240) ([`0188372`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/018837252e6b71214d5a5b198e7c67512332d9d9))


## 0.6.5 (2025-10-29)


### Features
* Adding support for FramesPerTask to set how many frames of rendering each task should aim to do. Takes precedence over ChunkSize. (#229) ([`d06d700`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/d06d700db7c7cd1b3340b7ecd4b60c7753f0b74e))
* Autodetect UE version in CondaPackages parameter (#196) ([`a201554`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/a20155474536e6126f84b0d8944e0b7d522b4ca3))
* Persistent Data Asset (#195) ([`5e6d1cc`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/5e6d1cc00287a9c6761b0f70859b208f89f2e70a))
* Reorganized user guides (#220) ([`72e53b6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/72e53b6ae68ead19c51ba60d9c1aa84655ce9986))

### Bug Fixes
* Adding a temporary patch to fix pydantic StringConstraints in Unreal 5.3's default Python (3.9.7). See https://github.com/pydantic/pydantic/issues/7745 (#233) ([`5a0d010`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/5a0d0102b559c43ef4566c27f1cc0f8105b63b88))
* Fixing include paths to support Unreal 5.3 (#231) ([`76d5d8e`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/76d5d8e447659ca1b75468da83d2081fceec6e8b))
* Switching job submission to run through a subprocess which is handled by a wrapper script which feeds status updates back to Unreal through stdout/prints for improved performance (#222) ([`6a6af2e`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/6a6af2ee69f587ccdb947e68eabea87f2b0b5e3e))


## 0.6.4 (2025-10-08)




## 0.6.3 (2025-09-30)



### Bug Fixes
* skip a test that passes in GitHub but fail in CodeBuild (#213) ([`7721f28`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/7721f289c2f28e0626927ab9033de2ffb632c0a0))

## 0.6.2 (2025-09-30)


### Features
* Update Perforce utils to sync dependent files (#207) ([`4a60a67`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/4a60a67566723bef9d8aa982947ac12d7237312b))
* Update Perforce utils to sync dependent files ([`4a60a67`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/4a60a67566723bef9d8aa982947ac12d7237312b))
* UI Simplification ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))
* UI Simplification ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))
* Visibility handling updates ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))

### Bug Fixes
* Logging configuration issue (#210) ([`53ba947`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/53ba9477472fb65ec88e9fc207a19ad6d7ea7b6b))
* fixed log config. Added troubleshooting guide for misconfigured MRQ. Also added more logs ([`53ba947`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/53ba9477472fb65ec88e9fc207a19ad6d7ea7b6b))
* Caching and using our deadline client for precache_clients method due to potential race condition with underlying clients cached with lru_cache (#205) ([`1f177db`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/1f177db20b08f143e7dd10df98bbdc9d9fa47ea2))
* Fix the problem where p4 utils is unable to log stuff ([`4a60a67`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/4a60a67566723bef9d8aa982947ac12d7237312b))
* chunk_size parameter in runData section (#204) ([`4d79a2d`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/4d79a2d9dc4a9995c3f5695ff9cf7b069b9826c1))
* resolve formatting issues ([`bb89146`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/bb89146549edc5ae420b84bddceed2778b109d9c))
* sonarqube issues fix ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))
* Add job ref to step in UnrealOpenJob.from_data_asset ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))
* remove code duplication ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))
* remove unused code ([`ca11214`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/ca1121433f8da36d1b32bfec3db937c636dddc19))
* Autodetect Project Plugins (#180) ([`86cb4a6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/86cb4a60059058217b6750cf722756857fc4889c))
* Autodetect Project Plugins ([`86cb4a6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/86cb4a60059058217b6750cf722756857fc4889c))

## 0.6.1 (2025-08-01)


### Features
* Using precache_clients in background thread for faster initial job submission (#178) ([`49870d2`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/49870d2af6dbbeac8f5cb9627db042cccdf93373))
* MRQ Job validation error message fixes (#161) ([`b26a928`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/b26a928dd8b1f6cbdc75187b4eb9b6541ba91c92))

### Bug Fixes
* Switching to use openjd_redacted_env for potentially sensitive environment variables. (#181) ([`586ca74`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/586ca74c5c9e5d4048edd29801336a4f9728bd14))
* Support ExtraCmdArgs several inputs (#177) ([`26548a5`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/26548a5ecc0f45913c3cf0ea4785f3602abd53b4))
* Error message in field: Contains empty elements or more than 50 of them with UE 5.5.4 (#154) (#176) ([`d2eee55`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/d2eee55fea9394c1a0857d52653d71868fddb8be))
* Parameters definitions are empty in MRQ UI when you first time create the job. But if you reset the data asset, then they appear (#175) ([`afd180c`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/afd180cb90c97fe52f56667cd8b1f2d031b44cc7))
* Resolve deprecation warnings (#174) ([`9a514bf`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/9a514bf4d5a24e0656c539ff0446851b86dd26b9))

## 0.6.0 (2025-07-16)


### Features
* Update render_job template to include Conda variables for SMF and update related docs (#164) ([`8c73fb1`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/8c73fb144aff7ed40ae64ca54773f999b8ed7670))
* persistent UI settings (#160) ([`f6a6530`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/f6a65301953e432824b02fd361fac4e583f7844e))
* Input validation (#145) ([`54747db`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/54747db678b9e27a117f9e6e8df20b78c8995edf))
* Developer Settings refactor (#142) ([`66996e6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/66996e6f990ef8959956163fa0570d2df7d412a3))
* Developer Settings fix. Linters compliance ([`66996e6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/66996e6f990ef8959956163fa0570d2df7d412a3))
* P4 Sync improvements (#144) ([`2e9800b`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/2e9800baf9702ddc081df7b474de546189ccb64d))
* P4 sync improvements ([`2e9800b`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/2e9800baf9702ddc081df7b474de546189ccb64d))
* P4 sync improvements. List only unique dependencies ([`2e9800b`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/2e9800baf9702ddc081df7b474de546189ccb64d))
* Support MPQ asset as render argument (#143) ([`f66391a`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/f66391a9a72488f5d9f8ac15e44b8533caf3546e))

### Bug Fixes
* Pinning model dependency to 0.8.x to prevent minor model updates from breaking us unexpectedly (#162) ([`7a2f824`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/7a2f824d5c10ce3405440944d9ca8c3ec960b887))
* Using parse_model to instantiate classes using default context ([`66497e1`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/66497e128fd1df79cf3ef0fd00ce835908aa052e))

## 0.5.0 (2025-03-17)


### Features
* support AWS Secrets Manager (#130) ([`b37d188`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/b37d18817ebe050cdf259d29be52f06dcfe65fef))
* Adding checks with warnings to the build_plugin script for common configuration problems which can cause job failures. (#133) ([`f546e53`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/f546e53bb66a28c0049cfc902d5aa84c0ee342a9))
* Switching to sorting tasks by ChunkId in DCM (#132) ([`1722d6e`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/1722d6ef8828b6db49cc63cd42429cb6ad885f3b))
* support Perforce (#101) ([`fa2ef80`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/fa2ef80309807dbb0c901e2d4c896f1681a8b898))


## 0.4.0 (2025-03-01)


### Features
* Updating build_plugin.py support script to add option for installing test content, skipping binary installation, and allowing running from the scripts directory. (#120) ([`61bb7d6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/61bb7d653afda86c638286939bdf6e1b42c6b0fb))
* Custom Submitters (#89) ([`b79202c`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/b79202ce1d2ea31b03df11f9e280dfa1099677a0))
* Updating build_plugin.py support script to remove unnecessary archiving and upload support and add additional installation support for building python libraries and installing both binaries and python code to the given Unreal installation plugins folder with a new --install option (#102) ([`2a63379`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/2a633797280b72879d88d4179572b0fe39e36535))
* Adding PythonRequirements to plugin to optionally install Python dependencies automatically. (#98) ([`26259ee`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/26259ee85fc1e754e38738567456d65934164246))


## 0.3.0 (2024-12-10)


### Features
* ExtraCmdArgsFile parameter to handle param length limit (#96) ([`3cc407d`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/3cc407de34d5204f8fcf3146e0394c39dbf44aa8))
* split MRQ Job level sequence into shot chunks (#78) ([`d47e734`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/d47e734fe0dec6b34d60065d2a778bd253a9c465))
* Script for producing plugin prebuild archive (#77) ([`57313a8`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/57313a8e2f450a7d34f3211a0b0fdd02d506506c))
* Updating default installed version path of unreal to 5.4 (Latest official release).  Changing some comments to reflect support for 5.2 and above.  Adding a registry check for most recently installed version which will override default when found.  It's no longer necessary for 'UnrealDeadlineCloudService' Plugins folder to exist for installation to work, only the Plugins folder needs to exist. (#72) ([`d8e2e6a`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/d8e2e6a92da2125a24617933eb8bd99886331abc))

### Bug Fixes
* Updating CHANGELOG processing to handle recent breaking changes in python-semantic-release (#95) ([`0081d9d`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/0081d9dae949643972ba5bd465f08ba1fb943344))
* Importing logger after adding install libraries to sys.path.  Setting uninstall files in submitter installer.  Adding logger to submitter installer. (#93) ([`417c605`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/417c605b14625ad59d143dcfdcc6dd67ba68c52f))

## 0.2.2 (2024-06-19)



### Bug Fixes
* rename duplicate prefix argument to unreal-plugin-directory (#62) ([`22bf103`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/22bf103a60b4647a3e4af0c951d68380c9100ca4))

## 0.2.1 (2024-05-01)

### Dependencies
* update deadline requirement from ==0.47.* to ==0.48.* (#52) ([`bf6ae92`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/bf6ae92a303a2f5b57fafef7a8a34939257a99bf))


## 0.2.0 (2024-04-01)

### BREAKING CHANGES
* public release (#38) ([`815940b`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/815940b5eb10681896d5e9422129cd2d62ec31ba))
* update minimum python version to 3.9 in hatch.toml (#38) ([`815940b`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/815940b5eb10681896d5e9422129cd2d62ec31ba))


### Bug Fixes
* Naming cleanup. (#42) ([`704b3d4`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/704b3d4988096a45341dfe17a845b5ef66b5fd53))


## 0.1.2 (2024-03-26)


### Features
* Adds telemetry events to submitter and adaptor (#27) ([`62c5e9e`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/62c5e9e1aa39775d6e531755b3e99ef13c28714f))


## 0.1.1 (2024-03-15)

### Chores
* update deps deadline-cloud 0.40 (#25) ([`cebd1c4`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/8817e0ffd4c65ced11f4c09645367894793ef43f))

## 0.1.0 (2024-03-08)

### BREAKING CHANGES
* **deps**: update openjd-adaptor-runtime to 0.5 (#21) ([`1c52c77`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/1c52c778b46558a6e212775f8884471a83bf63de))
* renamed openjd-unreal-engine to unreal-engine-openjd (#11) ([`2a6bd76`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/2a6bd76d269ce3cfe30028d73f29d4ecc616024b))


### Bug Fixes
* Add imports to init_unreal to fully load the plugin. (#18) ([`affa98f`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/affa98f12989bed4a92eba58e1e4db5d405a7dc2))

## 0.0.3 (2024-02-22)



### Bug Fixes
* add executable bit to depsBundle (#9) ([`c07eff7`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/c07eff7ade5f8e73cfdc2a43d85e7bf9f0df5258))

## 0.0.2 (2024-02-21)



### Bug Fixes
* **ci**: update project name and add another entrypoint for the adaptor ([`67818a6`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/67818a6a93344ac9d82389a6f9dfe1d36eb86a6e))

## 0.0.1 (2024-02-21)


### Features
* initial integration (#1) ([`96ff05e`](https://github.com/aws-deadline/deadline-cloud-for-unreal-engine/commit/96ff05e787fabfc375c7e379e9b87cd574774869))


