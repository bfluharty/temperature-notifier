# Temperature Notifier

A daily AWS Lambda that checks the local forecast and sends a Slack message when
batteries should be moved indoors or outdoors, or when fluids and paint should be
brought inside ahead of freezing weather.

When the forecast window reaches 35°F or below, the notifier asks you to bring
fluids and paint inside. Once the forecast window's minimum rises above 35°F, it
asks you to take them back out. Each notification is sent only once per crossing
of the threshold. If a battery action is also needed, both actions are combined
in one Slack message.

The notifier also checks the next 24 hours for consecutive cold periods: 12
hours at or below 32°F, 6 hours at or below 29°F, 3 hours at or below 27°F, or
1 hour at or below 24°F will trigger a water-drum draining reminder. After the
drum is marked drained, it sends a reattachment reminder once all temperatures
in the next 48 hours are above 35°F. These messages share the daily Slack
notification and the drum state is stored in SSM Parameter Store.

## Deploy

The project uses AWS SAM and targets Python 3.12. Install the SAM CLI, configure
AWS credentials, then run:

```powershell
sam build
sam deploy --guided
```

The checked-in SAM configuration uses a local build (`use_container = false`),
so Docker is not required for `sam build`.

The template creates an EventBridge Scheduler schedule that invokes the function
once per day at 6:30 AM. It defaults to `America/New_York`, including daylight
saving-time changes.

The Lambda handler is `temperature_notifier.main.lambda_handler`.

## Tests

Install test dependencies and run the isolated unit tests with:

```powershell
python -m pip install -r requirements-dev.txt
pytest
```

The application package lives in `src/temperature_notifier`; deployment
dependencies are in `src/requirements.txt`.
