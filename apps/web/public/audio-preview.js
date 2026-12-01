/* Quarter-second PCM blocks; bounded to a six-second window by the page. */
class OwnWordsAudioPreview extends AudioWorkletProcessor {
  constructor() { super(); this.block=new Int16Array(Math.round(sampleRate/4));this.position=0; }
  process(inputs) {
    const channel=inputs[0]?.[0];
    if(!channel)return true;
    for(const value of channel){
      this.block[this.position++]=Math.round(Math.max(-1,Math.min(1,value))*32767);
      if(this.position===this.block.length){
        this.port.postMessage(this.block,[this.block.buffer]);
        this.block=new Int16Array(this.position);this.position=0;
      }
    }
    return true;
  }
}
registerProcessor('ownwords-audio-preview',OwnWordsAudioPreview);
