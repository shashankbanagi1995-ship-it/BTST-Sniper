# Phase 4: Integration Testing - Live API Validation

## Overview

Integration tests validate the BTST scanner against the **live Groww API** to ensure real-world correctness. These tests:

- ✅ Verify API authentication and connection
- ✅ Test `fetch_ohlcv()` with real market data
- ✅ Validate response structure and data quality
- ✅ Confirm symbol format handling
- ✅ Test error scenarios with real API errors
- ✅ Measure performance metrics
- ✅ Verify chronological ordering and data completeness

## Prerequisites

### 1. Groww API Credentials

You need valid Groww API credentials with **F&O segment access enabled**.

**Get Credentials:**
1. Log in to [Groww](https://groww.in)
2. Navigate to Developer/API settings
3. Generate or approve today's API key
4. Copy your API key and secret

**Set Credentials:**

Create a `.env` file in the project root:

```bash
# .env
GROWW_API_KEY=your_api_key_here
GROWW_API_SECRET=your_api_secret_here
```

⚠️ **Security Warning**: Never commit `.env` to version control. It's already in `.gitignore`.

### 2. Python Environment

```bash
# Install dependencies (if not already done)
uv sync

# Or with pip:
pip install growwapi pytest pytest-timeout python-dotenv
```

### 3. Verify Connection

Test that your credentials work:

```bash
python -c "from groww_connection import connect; client = connect(); print('✓ Connected to Groww')"
```

## Running Integration Tests

### Run All Integration Tests

```bash
# Run integration tests only
pytest test_integration.py -v

# Run with markers to show which tests are integration tests
pytest test_integration.py -v -m integration
```

### Run Specific Test Classes

```bash
# Test API authentication only
pytest test_integration.py::TestGrowwAPIAuthentication -v

# Test fetch_ohlcv() with real data
pytest test_integration.py::TestFetchOHLCVLive -v

# Test error handling
pytest test_integration.py::TestErrorHandling -v
```

### Run Specific Test

```bash
pytest test_integration.py::TestFetchOHLCVLive::test_fetch_ohlcv_successful_live_call -v
```

### Run All Tests (Unit + Integration)

```bash
# Run everything
pytest -v

# Run everything including slow tests
pytest -v -m "integration or not slow"
```

### Skip Integration Tests

If you don't have credentials or want to skip slow tests:

```bash
# Skip integration tests (run unit tests only)
pytest test_scanner.py -v

# Or explicitly skip slow tests
pytest -v -m "not slow"
```

### Run with Timeout

Prevent hanging tests:

```bash
# Add 30-second timeout per test
pytest test_integration.py -v --timeout=30
```

## Test Organization

### Unit Tests (test_scanner.py)
- **Type**: Mocked, no API calls
- **Speed**: ~8 seconds for all 61 tests
- **Credentials**: Not required
- **Usage**: CI/CD pipelines, local development
- **Run**: `pytest test_scanner.py -v`

### Integration Tests (test_integration.py)
- **Type**: Live API calls
- **Speed**: ~30-60 seconds (depends on network)
- **Credentials**: Required (Groww API key/secret)
- **Usage**: Pre-deployment validation, periodic testing
- **Run**: `pytest test_integration.py -v`

### Combined Testing

```bash
# Run all tests with timing
pytest -v --timeout=30 --durations=10
```

## Test Categories

### Authentication Tests
Verify connection to Groww API:
```bash
pytest test_integration.py::TestGrowwAPIAuthentication -v
```

**What it tests:**
- Client authentication succeeds
- Client has required methods

### Live OHLCV Fetch Tests
Test real data fetching:
```bash
pytest test_integration.py::TestFetchOHLCVLive -v
```

**What it tests:**
- Successful API call returns data
- Response structure matches expectations
- Data is chronologically ordered
- Respects lookback_days parameter
- Multiple symbols fetch correctly
- Performance is acceptable
- Invalid symbols handled gracefully

### Data Validation Tests
Verify data quality:
```bash
pytest test_integration.py::TestOHLCVDataValidation -v
```

**What it tests:**
- Real data passes validation
- Metrics calculated correctly

### Symbol Format Tests
Test symbol transformation:
```bash
pytest test_integration.py::TestSymbolFormatHandling -v
```

**What it tests:**
- Underlying symbols correctly converted to NSE CASH format
- API accepts the format

### Error Handling Tests
Verify error scenarios:
```bash
pytest test_integration.py::TestErrorHandling -v
```

**What it tests:**
- Empty symbols handled
- Whitespace-only symbols handled
- Special characters handled
- Invalid lookback values handled

### Concurrency Tests
Performance under load:
```bash
pytest test_integration.py::TestConcurrency -v
```

**What it tests:**
- Sequential symbol fetching
- Performance timing baseline

### Data Quality Tests
Realistic data validation:
```bash
pytest test_integration.py::TestDataQuality -v
```

**What it tests:**
- Price continuity (no >50% jumps)
- Volume consistency (no extreme outliers)

## Interpreting Test Results

### ✅ All Passed
```
61 passed in 45.23s
```
System is working correctly with live API.

### ⏭️ Skipped (No Credentials)
```
60 passed, 56 skipped in 8.04s
[Integration tests skipped: Groww credentials not found]
```
Unit tests pass. Run with `.env` to enable integration tests.

### ❌ Failed
```
TestFetchOHLCVLive::test_fetch_ohlcv_successful_live_call FAILED
```

**Troubleshooting**:
1. Check `.env` file exists and has valid credentials
2. Verify API key is approved in Groww dashboard (daily approval required)
3. Check internet connection
4. Check rate limits not exceeded (10 req/sec limit)
5. Try a different symbol (primary test uses RELIANCE)

### ⏱️ Timeout
```
FAILED - TimeoutError: test did not complete within 30 seconds
```

**Solutions**:
1. Increase timeout: `pytest --timeout=60`
2. Check network speed
3. Try at off-peak times
4. Reduce number of symbols tested

## Performance Baseline

### Expected Timing

| Test | Typical Time |
|------|--------------|
| Single symbol OHLCV fetch | 1-3 seconds |
| 3 symbols sequential | 5-10 seconds |
| Full integration suite | 30-60 seconds |
| All tests (unit + integration) | 40-70 seconds |

### Performance Tips

1. **Fewer symbols**: Modify `sample_symbols` in conftest.py
2. **Shorter lookback**: Use `lookback_days=50` instead of 100
3. **Run selectively**: Test specific test class only
4. **Time of day**: Lower latency during market hours

## Environment Variables

### Optional Configuration

```bash
# .env
GROWW_API_KEY=your_key
GROWW_API_SECRET=your_secret

# Optional: Override default test symbols
TEST_SYMBOL=TCS
TEST_SYMBOLS=RELIANCE,TCS,INFY,HDFC,LT
```

## CI/CD Integration

### GitHub Actions Example

```yaml
name: Integration Tests

on: [push, pull_request]

jobs:
  integration-tests:
    runs-on: ubuntu-latest
    
    steps:
      - uses: actions/checkout@v3
      
      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'
      
      - name: Install dependencies
        run: |
          pip install growwapi pytest pytest-timeout
      
      - name: Run integration tests
        env:
          GROWW_API_KEY: ${{ secrets.GROWW_API_KEY }}
          GROWW_API_SECRET: ${{ secrets.GROWW_API_SECRET }}
        run: |
          pytest test_integration.py -v --timeout=30
```

## Troubleshooting

### "Groww credentials are missing"

**Solution**: Create `.env` file with credentials:
```bash
echo "GROWW_API_KEY=your_key" > .env
echo "GROWW_API_SECRET=your_secret" >> .env
```

### "Symbol not found"

Some symbols may not exist or have limited history. Test with major symbols:
- RELIANCE (most liquid)
- TCS (consistent data)
- INFY (good volume)

### "Rate limit exceeded"

If you see rate limit errors:
1. Wait a minute before retrying
2. Run fewer tests
3. Reduce number of symbols
4. Check Groww rate limits (10 req/sec = 600 req/min)

### "Connection timeout"

Check:
1. Internet connection: `ping google.com`
2. Groww API status: Check Groww status page
3. Network firewall: May block API calls
4. Increase timeout: `pytest --timeout=60`

### "Invalid credentials"

1. Verify API key in Groww dashboard
2. Check for daily API approval (required daily)
3. Ensure F&O segment is enabled on account
4. Try generating a new API key

## Metrics and Monitoring

### What Gets Tested

| Aspect | Unit Tests | Integration Tests |
|--------|-----------|------------------|
| Calculation logic | ✅ | ✅ (live data) |
| API format handling | ✅ (mocked) | ✅ (real API) |
| Error scenarios | ✅ (simulated) | ✅ (real errors) |
| Performance | ✅ (simulated) | ✅ (real timing) |
| Data quality | ✅ (synthetic) | ✅ (real data) |
| Network reliability | ❌ | ✅ |

### Output Capture

Tests log API calls and responses for debugging:

```python
# In test_integration.py, any fetch_ohlcv() call generates debug output
# Check pytest verbose output for detailed API interactions
```

## Best Practices

1. **Run unit tests first**: `pytest test_scanner.py`
2. **Then integration tests**: `pytest test_integration.py`
3. **Before deployment**: Run full suite with `pytest -v`
4. **Local testing**: Skip integration if no credentials
5. **CI/CD**: Include integration tests with rate limit awareness
6. **Monitoring**: Track performance metrics over time

## Next Steps

After integration testing validates live API functionality:

1. **Phase 5**: Production monitoring (logging, alerting, health checks)
2. **Phase 6**: Performance optimization (parallel fetching, caching)
3. **Phase 7**: Extended features (retry logic, circuit breakers)
4. **Deployment**: Use integration test suite as pre-deployment gate

## Quick Reference

```bash
# Setup
echo "GROWW_API_KEY=..." > .env
echo "GROWW_API_SECRET=..." >> .env

# Run tests
pytest test_integration.py -v                # All integration tests
pytest test_integration.py::TestFetchOHLCVLive -v  # Live fetch only
pytest -v                                    # All tests (unit + integration)
pytest test_scanner.py -v                    # Unit only (no credentials needed)

# Troubleshoot
pytest test_integration.py::TestGrowwAPIAuthentication -v  # Check credentials
python -c "from groww_connection import connect; connect(); print('✓')"  # Quick auth check

# Performance
pytest test_integration.py -v --durations=10  # Show slowest tests
time pytest test_integration.py -q             # Total execution time
```
