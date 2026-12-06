// @vitest-environment jsdom
import {it,expect} from 'vitest';
import {render,cleanup} from '@testing-library/react';
import {HighlightedText} from './HighlightedText';
it('highlights validated inflections and longest phrases without partial-word matches or HTML',()=>{
 const {container}=render(<HighlightedText text={'I took ownership. The ownerships changed. <script>alert(1)</script>'} terms={['took ownership','ownership','<script>']}/>);
 expect([...container.querySelectorAll('mark')].map(m=>m.textContent)).toEqual(['took ownership']);
 expect(container.querySelector('script')).toBeNull();cleanup();
});
