# Deploy to Hugging Face Spaces

GroundTruth uses a FastAPI backend (`app.py`) to serve both the pre-computed `recommendations.json` data and the pre-built React frontend in `console/dist`. Because everything is static or pre-computed, it deploys seamlessly to a free Hugging Face Space.

## Prerequisites
1. A free [Hugging Face](https://huggingface.co/) account.
2. An Access Token with **write** permissions (`HF_TOKEN` in your `.env` file). You can create one at [Settings > Access Tokens](https://huggingface.co/settings/tokens).

## Step-by-step

### 1. Create the Space
1. Go to [huggingface.co/spaces](https://huggingface.co/spaces) and click **Create new Space**.
2. **Space name:** `groundtruth` (or whatever you prefer)
3. **License:** Apache 2.0
4. **Space SDK:** Docker
5. **Space Hardware:** Blank (the free tier)
6. Click **Create Space**.

### 2. Configure the Space
1. In your new Space, click on **Settings**.
2. Scroll down to **Variables and secrets**.
3. Click **New secret**.
   - **Name:** `GEMINI_API_KEY`
   - **Value:** Paste your Gemini API key here.
   *(The app needs this if you ever run live queries, though the demo uses pre-computed data. It's safe to include for completion.)*

### 3. Push the Code
Open your terminal in the `GroundTruth-main` directory and run:

```bash
# Initialize git if you haven't already
git init
git add .
git commit -m "Initial commit for HF Spaces"

# Add the Hugging Face Space as a remote (replace <username> with your HF username)
git remote add space https://huggingface.co/spaces/<username>/groundtruth

# Push the code
git push space main
```

*(Note: Hugging Face will ask for your credentials. Use your HF username and your write-access token as the password.)*

### 4. Verify the Deployment
Once the push completes, Hugging Face will automatically build the Docker image (this takes a couple of minutes).

1. The Space status will change from **Building** to **Running**.
2. Go to `https://huggingface.co/spaces/<username>/groundtruth`. The three-panel GroundTruth console should load.
3. Test the API health endpoint: `https://<username>-groundtruth.hf.space/api/health`
   It should return: `{"status":"ok", "delivery_verified":true}`
